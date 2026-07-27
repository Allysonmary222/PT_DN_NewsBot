import os
import logging
import asyncio
import feedparser
import html
from datetime import datetime, timedelta
from typing import List, Dict
from telegram import Bot, Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, JobQueue
import pytz

# ==================== CONFIGURATION ====================
TOKEN = os.environ.get("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
PORTUGAL_TZ = pytz.timezone('Europe/Lisbon')

# Portuguese News RSS Feeds (No API keys required)
RSS_FEEDS = {
    "dn": {
        "url": "https://www.dn.pt/rss/ultimas/",
        "name": "Diário de Notícias",
        "icon": "📰"
    },
    "publico": {
        "url": "https://www.publico.pt/rss/ultimas",
        "name": "Público",
        "icon": "📋"
    },
    "expresso": {
        "url": "https://expresso.pt/rss",
        "name": "Expresso",
        "icon": "📌"
    },
    "sapo": {
        "url": "https://noticias.sapo.pt/rss/ultimas/",
        "name": "SAPO Notícias",
        "icon": "🌐"
    },
    "observador": {
        "url": "https://observador.pt/feed/",
        "name": "Observador",
        "icon": "🔍"
    },
    "jpn": {
        "url": "https://www.jpn.up.pt/?feed=rss2",
        "name": "JPN - Jornalismo Porto",
        "icon": "📘"
    }
}

# ==================== LOGGING ====================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==================== DATA STORAGE ====================
# In-memory cache to avoid duplicate posts
sent_entries: Dict[str, List[str]] = {}
MAX_CACHE_SIZE = 200

def cleanup_cache():
    """Clean old entries from cache to prevent memory issues"""
    for feed_key in list(sent_entries.keys()):
        if len(sent_entries[feed_key]) > MAX_CACHE_SIZE:
            sent_entries[feed_key] = sent_entries[feed_key][-MAX_CACHE_SIZE:]

# ==================== NEWS FETCHER ====================
def fetch_news(feed_key: str) -> List[Dict]:
    """Fetch and parse RSS feed from a specific source"""
    feed_config = RSS_FEEDS.get(feed_key)
    if not feed_config:
        return []

    try:
        feed = feedparser.parse(feed_config["url"])
        articles = []

        for entry in feed.entries[:10]:  # Get latest 10
            # Generate a unique ID for this article
            entry_id = entry.get("id") or entry.get("link") or entry.get("title")
            if not entry_id:
                continue

            # Extract content
            title = html.unescape(entry.get("title", "Sem título"))
            link = entry.get("link", "#")
            summary = html.unescape(entry.get("summary", ""))
            published = entry.get("published", "")
            author = entry.get("author", "")

            # Clean HTML tags from summary
            import re
            summary = re.sub(r'<[^>]+>', '', summary)
            summary = summary[:300] + "..." if len(summary) > 300 else summary

            articles.append({
                "id": entry_id,
                "title": title,
                "link": link,
                "summary": summary,
                "published": published,
                "author": author,
                "source": feed_config["name"],
                "icon": feed_config["icon"]
            })

        return articles

    except Exception as e:
        logger.error(f"Error fetching {feed_key}: {e}")
        return []

def get_all_news() -> List[Dict]:
    """Fetch news from all configured RSS feeds"""
    all_articles = []
    
    for feed_key in RSS_FEEDS.keys():
        articles = fetch_news(feed_key)
        
        # Filter out duplicates
        if feed_key not in sent_entries:
            sent_entries[feed_key] = []
            
        for article in articles:
            if article["id"] not in sent_entries[feed_key]:
                sent_entries[feed_key].append(article["id"])
                all_articles.append(article)
        
        cleanup_cache()
    
    # Sort by source order (maintain feed order)
    return all_articles

# ==================== MESSAGE FORMATTER ====================
def format_news_message(article: Dict) -> str:
    """Format a single news article into a Telegram message"""
    published = article.get("published", "")
    author_text = f"\n✍️ {article['author']}" if article.get("author") else ""
    
    return f"""📰 **{article['source']}** {article['icon']}

<b>{article['title']}</b>

📝 {article['summary']}

📅 {published}{author_text}

🔗 <a href="{article['link']}">Ler notícia completa</a>
"""

# ==================== BOT COMMANDS ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send a welcome message when /start is issued"""
    welcome_text = f"""🇵🇹 **Bem-vindo ao PT_DN_NewsBot!**

Este bot envia as últimas notícias de Portugal automaticamente.

📰 **Fontes disponíveis:**
"""
    for key, feed in RSS_FEEDS.items():
        welcome_text += f"\n{feed['icon']} {feed['name']}"

    welcome_text += f"""

📌 **Comandos disponíveis:**
/start - Mostrar esta mensagem
/noticias - Buscar as últimas notícias agora
/configurar - Escolher quais fontes receber
/ajuda - Ajuda e suporte

📅 Atualizações automáticas a cada 30 minutos.
"""

    keyboard = [
        [InlineKeyboardButton("📰 Últimas Notícias", callback_data="get_news")],
        [InlineKeyboardButton("⚙️ Configurar Fontes", callback_data="configure")],
        [InlineKeyboardButton("❓ Ajuda", callback_data="help")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        welcome_text,
        parse_mode="Markdown",
        reply_markup=reply_markup
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send help message"""
    help_text = """📖 **Ajuda - PT_DN_NewsBot**

Este bot agrega notícias de várias fontes portuguesas:

• **Diário de Notícias** - Últimas notícias de Portugal
• **Público** - Notícias gerais
• **Expresso** - Notícias e opinião
• **SAPO Notícias** - Agregador nacional
• **Observador** - Notícias atualizadas
• **JPN** - Notícias do Porto

**Comandos:**
/start - Menu principal
/noticias - Buscar notícias agora
/configurar - Escolher fontes (em breve)

O bot envia notificações automáticas a cada 30 minutos.

Dúvidas? Entre em contato com o administrador.
"""
    await update.message.reply_text(help_text, parse_mode="Markdown")

async def get_news_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fetch and send latest news on demand"""
    await update.message.reply_text("📡 A buscar as últimas notícias...")

    articles = get_all_news()
    
    if not articles:
        await update.message.reply_text("😕 Não foram encontradas novas notícias no momento. Tente novamente mais tarde.")
        return

    # Send articles in groups of 3 to avoid flooding
    for i in range(0, min(len(articles), 9), 3):
        group = articles[i:i+3]
        for article in group:
            try:
                await update.message.reply_text(
                    format_news_message(article),
                    parse_mode="HTML",
                    disable_web_page_preview=False
                )
                await asyncio.sleep(0.5)  # Avoid rate limiting
            except Exception as e:
                logger.error(f"Error sending article: {e}")

    total = len(articles[:9])
    await update.message.reply_text(f"✅ Enviadas {total} notícias recentes!")

# ==================== AUTO-NEWS JOB ====================
async def auto_send_news(context: ContextTypes.DEFAULT_TYPE):
    """Background job to send news automatically"""
    job_data = context.job.data
    chat_id = job_data.get("chat_id")

    if not chat_id:
        logger.error("No chat_id found in job data")
        return

    try:
        articles = get_all_news()
        
        if not articles:
            logger.info(f"No new articles for chat {chat_id}")
            return

        # Send only the latest 3 articles in auto mode
        for article in articles[:3]:
            await context.bot.send_message(
                chat_id=chat_id,
                text=format_news_message(article),
                parse_mode="HTML",
                disable_web_page_preview=False
            )
            await asyncio.sleep(0.5)

        logger.info(f"Sent {len(articles[:3])} new articles to chat {chat_id}")

    except Exception as e:
        logger.error(f"Error in auto_send_news: {e}")

async def start_auto_news(application: Application, chat_id: int):
    """Start automatic news delivery for a chat"""
    job_queue = application.job_queue
    if not job_queue:
        logger.error("Job queue is not available")
        return

    # Remove existing job for this chat if any
    current_jobs = job_queue.jobs()
    for job in current_jobs:
        if job.name == f"auto_news_{chat_id}":
            job.schedule_removal()

    # Schedule new job: every 30 minutes
    job_queue.run_repeating(
        auto_send_news,
        interval=1800,  # 30 minutes in seconds
        first=10,  # Start after 10 seconds
        name=f"auto_news_{chat_id}",
        data={"chat_id": chat_id}
    )
    
    logger.info(f"Started auto-news for chat {chat_id}")

# ==================== CALLBACK HANDLERS ====================
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard button presses"""
    query = update.callback_query
    await query.answer()

    if query.data == "get_news":
        await query.message.reply_text("📡 A buscar notícias...")
        articles = get_all_news()
        
        if not articles:
            await query.message.reply_text("😕 Sem notícias novas no momento.")
            return

        for article in articles[:5]:
            await query.message.reply_text(
                format_news_message(article),
                parse_mode="HTML",
                disable_web_page_preview=False
            )
            await asyncio.sleep(0.5)

    elif query.data == "configure":
        await query.message.reply_text(
            "⚙️ **Configuração de Fontes**\n\n"
            "Esta funcionalidade está em desenvolvimento.\n"
            "Por enquanto, você recebe todas as fontes disponíveis.",
            parse_mode="Markdown"
        )

    elif query.data == "help":
        await help_command(update, context)

# ==================== ERROR HANDLER ====================
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Log errors caused by updates"""
    logger.error(f"Update {update} caused error {context.error}")

# ==================== HEALTH CHECK ====================
async def health_check(application: Application):
    """Simple health check for Railway"""
    logger.info("✅ Bot is healthy and running")

# ==================== MAIN ====================
async def main():
    """Start the bot"""
    # Validate token
    if not TOKEN or TOKEN == "YOUR_BOT_TOKEN_HERE":
        logger.error("BOT_TOKEN environment variable not set!")
        return

    # Create application
    application = Application.builder().token(TOKEN).build()

    # Add command handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("ajuda", help_command))
    application.add_handler(CommandHandler("noticias", get_news_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("news", get_news_command))

    # Add callback handler for inline buttons
    application.add_handler(CallbackQueryHandler(button_callback))

    # Add error handler
    application.add_error_handler(error_handler)

    # Start the bot
    await application.initialize()
    await application.start()

    # Start webhook (for Railway) or polling
    port = int(os.environ.get("PORT", 8080))
    webhook_url = os.environ.get("WEBHOOK_URL", None)

    if webhook_url:
        # Webhook mode for production
        await application.bot.set_webhook(url=f"{webhook_url}/webhook")
        logger.info(f"Webhook set to {webhook_url}")
        
        # Start web server
        from telegram.ext import Updater
        updater = Updater(token=TOKEN, application=application)
        updater.start_webhook(
            listen="0.0.0.0",
            port=port,
            url_path=TOKEN,
            webhook_url=f"{webhook_url}/{TOKEN}"
        )
        
        # Schedule auto-news for webhook mode (example chat, you'd store this)
        # In production, you'd fetch chat IDs from a database
        await start_auto_news(application, -1001234567890)  # Replace with your chat ID
        
        logger.info(f"Bot started in webhook mode on port {port}")
        
        # Keep the bot running
        while True:
            await asyncio.sleep(3600)
    else:
        # Polling mode for development
        await application.updater.start_polling()
        
        # Schedule auto-news for polling mode
        await start_auto_news(application, -1001234567890)  # Replace with your chat ID
        
        logger.info("Bot started in polling mode")
        await asyncio.Event().wait()  # Keep running

# ==================== ENTRY POINT ====================
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}")

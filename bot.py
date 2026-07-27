import os
import logging
import asyncio
import feedparser
import html
import re
from datetime import datetime
from typing import List, Dict
from telegram import Bot, Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler
import pytz

# ==================== CONFIGURATION ====================
TOKEN = os.environ.get("BOT_TOKEN")
PORT = int(os.environ.get("PORT", 8080))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")  # Railway provides this automatically

# Validate token
if not TOKEN:
    logging.error("❌ BOT_TOKEN environment variable is not set!")
    exit(1)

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
    }
}

# ==================== LOGGING ====================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==================== DATA STORAGE ====================
sent_entries: Dict[str, List[str]] = {}
subscribed_chats: List[int] = []  # Store chat IDs for auto-news

# ==================== NEWS FETCHER ====================
def fetch_news(feed_key: str) -> List[Dict]:
    """Fetch and parse RSS feed from a specific source"""
    feed_config = RSS_FEEDS.get(feed_key)
    if not feed_config:
        return []

    try:
        feed = feedparser.parse(feed_config["url"])
        articles = []

        for entry in feed.entries[:10]:
            entry_id = entry.get("id") or entry.get("link") or entry.get("title")
            if not entry_id:
                continue

            title = html.unescape(entry.get("title", "Sem título"))
            link = entry.get("link", "#")
            summary = html.unescape(entry.get("summary", ""))
            published = entry.get("published", "")
            
            # Clean HTML from summary
            summary = re.sub(r'<[^>]+>', '', summary)
            summary = summary[:300] + "..." if len(summary) > 300 else summary

            articles.append({
                "id": entry_id,
                "title": title,
                "link": link,
                "summary": summary,
                "published": published,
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
        
        if feed_key not in sent_entries:
            sent_entries[feed_key] = []
            
        for article in articles:
            if article["id"] not in sent_entries[feed_key]:
                sent_entries[feed_key].append(article["id"])
                all_articles.append(article)
        
        # Keep cache manageable
        if len(sent_entries[feed_key]) > 200:
            sent_entries[feed_key] = sent_entries[feed_key][-200:]
    
    return all_articles

# ==================== MESSAGE FORMATTER ====================
def format_news_message(article: Dict) -> str:
    """Format a single news article into a Telegram message"""
    published = article.get("published", "")
    
    return f"""📰 **{article['source']}** {article['icon']}

<b>{article['title']}</b>

📝 {article['summary']}

📅 {published}

🔗 <a href="{article['link']}">Ler notícia completa</a>
"""

# ==================== BOT COMMANDS ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send a welcome message when /start is issued"""
    chat_id = update.effective_chat.id
    
    # Subscribe user to auto-news
    if chat_id not in subscribed_chats:
        subscribed_chats.append(chat_id)
        logger.info(f"New subscriber: {chat_id}")
    
    welcome_text = f"""🇵🇹 **Bem-vindo ao PT_DN_NewsBot!**

Este bot envia as últimas notícias de Portugal automaticamente.

📰 **Fontes disponíveis:**
• 📰 Diário de Notícias
• 📋 Público
• 📌 Expresso
• 🌐 SAPO Notícias
• 🔍 Observador

📌 **Comandos:**
/start - Menu principal
/noticias - Buscar últimas notícias agora
/subscribe - Receber notícias automaticamente
/unsubscribe - Parar de receber notícias
/ajuda - Ajuda

🔄 Notificações automáticas a cada 30 minutos.
"""

    keyboard = [
        [InlineKeyboardButton("📰 Últimas Notícias", callback_data="get_news")],
        [InlineKeyboardButton("🔔 Subscrever Notícias", callback_data="subscribe")],
        [InlineKeyboardButton("🔕 Cancelar Subscrição", callback_data="unsubscribe")],
        [InlineKeyboardButton("❓ Ajuda", callback_data="help")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        welcome_text,
        parse_mode="Markdown",
        reply_markup=reply_markup
    )

async def subscribe(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Subscribe user to automatic news"""
    chat_id = update.effective_chat.id
    
    if chat_id not in subscribed_chats:
        subscribed_chats.append(chat_id)
        await update.message.reply_text("✅ **Subscrição ativada!**\n\nVocê receberá notícias automaticamente a cada 30 minutos.", parse_mode="Markdown")
        logger.info(f"User {chat_id} subscribed")
    else:
        await update.message.reply_text("ℹ️ Você já está subscrito!", parse_mode="Markdown")

async def unsubscribe(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Unsubscribe user from automatic news"""
    chat_id = update.effective_chat.id
    
    if chat_id in subscribed_chats:
        subscribed_chats.remove(chat_id)
        await update.message.reply_text("✅ **Subscrição cancelada!**\n\nVocê não receberá mais notícias automáticas.", parse_mode="Markdown")
        logger.info(f"User {chat_id} unsubscribed")
    else:
        await update.message.reply_text("ℹ️ Você não está subscrito.", parse_mode="Markdown")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send help message"""
    help_text = """📖 **Ajuda - PT_DN_NewsBot**

**Como usar:**
1. Use /noticias para ver as últimas notícias
2. Use /subscribe para receber notícias automaticamente
3. Use /unsubscribe para parar de receber

**Fontes de notícias:**
• Diário de Notícias
• Público
• Expresso
• SAPO Notícias
• Observador

**Comandos:**
/start - Menu principal
/noticias - Buscar notícias agora
/subscribe - Ativar notificações
/unsubscribe - Desativar notificações
/ajuda - Esta mensagem

Desenvolvido com ❤️ para Portugal
"""
    await update.message.reply_text(help_text, parse_mode="Markdown")

async def get_news_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Fetch and send latest news on demand"""
    await update.message.reply_text("📡 A buscar as últimas notícias...")

    articles = get_all_news()
    
    if not articles:
        await update.message.reply_text("😕 Não foram encontradas notícias no momento. Tente novamente mais tarde.")
        return

    # Send articles (max 5 to avoid spam)
    count = 0
    for article in articles[:5]:
        try:
            await update.message.reply_text(
                format_news_message(article),
                parse_mode="HTML",
                disable_web_page_preview=False
            )
            await asyncio.sleep(0.5)
            count += 1
        except Exception as e:
            logger.error(f"Error sending article: {e}")

    await update.message.reply_text(f"✅ Enviadas {count} notícias recentes!")

# ==================== AUTO-NEWS JOB ====================
async def auto_send_news(context: ContextTypes.DEFAULT_TYPE):
    """Background job to send news automatically to all subscribers"""
    if not subscribed_chats:
        logger.info("No subscribers yet")
        return

    try:
        articles = get_all_news()
        
        if not articles:
            logger.info("No new articles found")
            return

        # Send only the latest 3 articles
        for chat_id in subscribed_chats:
            try:
                for article in articles[:3]:
                    await context.bot.send_message(
                        chat_id=chat_id,
                        text=format_news_message(article),
                        parse_mode="HTML",
                        disable_web_page_preview=False
                    )
                    await asyncio.sleep(0.3)
                logger.info(f"Sent {len(articles[:3])} articles to chat {chat_id}")
            except Exception as e:
                logger.error(f"Error sending to {chat_id}: {e}")

    except Exception as e:
        logger.error(f"Error in auto_send_news: {e}")

# ==================== CALLBACK HANDLERS ====================
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard button presses"""
    query = update.callback_query
    await query.answer()
    chat_id = update.effective_chat.id

    if query.data == "get_news":
        await query.message.reply_text("📡 A buscar notícias...")
        articles = get_all_news()
        
        if not articles:
            await query.message.reply_text("😕 Sem notícias novas no momento.")
            return

        count = 0
        for article in articles[:5]:
            await query.message.reply_text(
                format_news_message(article),
                parse_mode="HTML",
                disable_web_page_preview=False
            )
            await asyncio.sleep(0.5)
            count += 1
        await query.message.reply_text(f"✅ Enviadas {count} notícias!")

    elif query.data == "subscribe":
        if chat_id not in subscribed_chats:
            subscribed_chats.append(chat_id)
            await query.message.reply_text("✅ **Subscrição ativada!**\n\nVocê receberá notícias automaticamente a cada 30 minutos.", parse_mode="Markdown")
        else:
            await query.message.reply_text("ℹ️ Você já está subscrito!", parse_mode="Markdown")

    elif query.data == "unsubscribe":
        if chat_id in subscribed_chats:
            subscribed_chats.remove(chat_id)
            await query.message.reply_text("✅ **Subscrição cancelada!**", parse_mode="Markdown")
        else:
            await query.message.reply_text("ℹ️ Você não está subscrito.", parse_mode="Markdown")

    elif query.data == "help":
        await help_command(update, context)

# ==================== ERROR HANDLER ====================
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Log errors caused by updates"""
    logger.error(f"Update {update} caused error {context.error}")

# ==================== WEBHOOK HANDLER ====================
async def webhook(request):
    """Handle webhook requests from Telegram"""
    from telegram import Update as TelegramUpdate
    from telegram.ext import Application
    
    # Parse the incoming request
    if request.method == "POST":
        try:
            data = await request.json()
            update = TelegramUpdate.de_json(data, bot_application.bot)
            await bot_application.process_update(update)
            return {"status": "ok"}
        except Exception as e:
            logger.error(f"Webhook error: {e}")
            return {"status": "error", "message": str(e)}
    
    return {"status": "ok"}

# ==================== HEALTH CHECK ====================
async def health_check():
    """Simple health check endpoint"""
    return {"status": "healthy", "subscribers": len(subscribed_chats)}

# ==================== MAIN ====================
async def main():
    """Start the bot"""
    global bot_application
    
    logger.info("🚀 Starting PT_DN_NewsBot...")
    
    # Create application
    bot_application = Application.builder().token(TOKEN).build()
    
    # Add command handlers
    bot_application.add_handler(CommandHandler("start", start))
    bot_application.add_handler(CommandHandler("ajuda", help_command))
    bot_application.add_handler(CommandHandler("help", help_command))
    bot_application.add_handler(CommandHandler("noticias", get_news_command))
    bot_application.add_handler(CommandHandler("news", get_news_command))
    bot_application.add_handler(CommandHandler("subscribe", subscribe))
    bot_application.add_handler(CommandHandler("unsubscribe", unsubscribe))
    
    # Add callback handler for inline buttons
    bot_application.add_handler(CallbackQueryHandler(button_callback))
    
    # Add error handler
    bot_application.add_error_handler(error_handler)
    
    # Initialize
    await bot_application.initialize()
    await bot_application.start()
    
    # Setup job queue for auto-news
    job_queue = bot_application.job_queue
    if job_queue:
        # Run every 30 minutes, first run after 10 seconds
        job_queue.run_repeating(
            auto_send_news,
            interval=1800,  # 30 minutes
            first=10  # Start after 10 seconds
        )
        logger.info("⏰ Auto-news job scheduled (every 30 minutes)")
    
    # Use webhook mode on Railway
    if WEBHOOK_URL:
        # Webhook mode for production
        webhook_path = f"/{TOKEN}"
        full_webhook_url = f"{WEBHOOK_URL}{webhook_path}"
        
        await bot_application.bot.set_webhook(url=full_webhook_url)
        logger.info(f"✅ Webhook set to: {full_webhook_url}")
        
        # Start web server
        from aiohttp import web
        
        app = web.Application()
        app.router.add_post(webhook_path, webhook)
        app.router.add_get("/health", health_check)
        
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, host="0.0.0.0", port=PORT)
        await site.start()
        
        logger.info(f"🌐 Webhook server running on port {PORT}")
        logger.info(f"✅ Bot is ready with {len(subscribed_chats)} subscribers")
        
        # Keep the server running
        await asyncio.Event().wait()
    else:
        # Polling mode for local development
        await bot_application.updater.start_polling()
        logger.info("✅ Bot started in polling mode")
        await asyncio.Event().wait()

# ==================== ENTRY POINT ====================
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        exit(1)

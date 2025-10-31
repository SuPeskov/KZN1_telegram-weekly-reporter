import os
import logging
import sqlite3
from datetime import datetime, timedelta, time
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv('BOT_TOKEN')
SOURCE_CHAT_ID = os.getenv('SOURCE_CHAT_ID')
DESTINATION_CHAT_ID = os.getenv('DESTINATION_CHAT_ID')

DB_FILE = 'messages.db'

def init_database():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_text TEXT,
            message_type TEXT,
            file_id TEXT,
            from_user TEXT,
            message_date TIMESTAMP,
            chat_id TEXT
        )
    ''')
    conn.commit()
    conn.close()
    logger.info("База данных инициализирована")

def store_message_db(message_text, message_type, file_id, from_user, message_date, chat_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO messages (message_text, message_type, file_id, from_user, message_date, chat_id) VALUES (?, ?, ?, ?, ?, ?)',
            (message_text, message_type, file_id, from_user, message_date, chat_id)
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f"Ошибка при сохранении сообщения в БД: {e}")

def get_messages_last_week(chat_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        seven_days_ago = datetime.now() - timedelta(days=7)
        
        cursor.execute(
            'SELECT message_text, message_type, file_id, from_user, message_date FROM messages WHERE chat_id = ? AND message_date >= ? ORDER BY message_date ASC',
            (chat_id, seven_days_ago.isoformat())
        )
        
        messages = []
        for row in cursor.fetchall():
            messages.append({
                'text': row[0],
                'type': row[1],
                'file_id': row[2],
                'from_user': row[3],
                'date': datetime.fromisoformat(row[4])
            })
        
        conn.close()
        return messages
    except Exception as e:
        logger.error(f"Ошибка при получении сообщений из БД: {e}")
        return []

async def start(update, context):
    await update.message.reply_text(
        'Привет! Я бот для пересылки сообщений.\n\n'
        'Команды:\n'
        '/start - показать это сообщение\n'
        '/forward_now - немедленно переслать сообщения за последние 7 дней\n'
        '/status - показать статус бота'
    )

async def status(update, context):
    if not SOURCE_CHAT_ID or not DESTINATION_CHAT_ID:
        await update.message.reply_text('Бот не настроен! Установите переменные окружения.')
        return
    
    messages_count = len(get_messages_last_week(SOURCE_CHAT_ID))
    await update.message.reply_text(
        f'Статус бота:\n'
        f'Исходный чат ID: {SOURCE_CHAT_ID}\n'
        f'Целевой чат ID: {DESTINATION_CHAT_ID}\n'
        f'Сообщений за последние 7 дней: {messages_count}\n'
        f'Бот активен и готов к работе!'
    )

async def collect_message(update, context):
    if not update.message or not SOURCE_CHAT_ID:
        return
    
    if str(update.message.chat_id) == SOURCE_CHAT_ID:
        message_type = 'text'
        message_text = ''
        file_id = None
        
        if update.message.text:
            message_type = 'text'
            message_text = update.message.text
        elif update.message.photo:
            message_type = 'photo'
            message_text = update.message.caption or ''
            file_id = update.message.photo[-1].file_id
        elif update.message.video:
            message_type = 'video'
            message_text = update.message.caption or ''
            file_id = update.message.video.file_id
        elif update.message.document:
            message_type = 'document'
            message_text = update.message.caption or ''
            file_id = update.message.document.file_id
        elif update.message.voice:
            message_type = 'voice'
            message_text = ''
            file_id = update.message.voice.file_id
        elif update.message.audio:
            message_type = 'audio'
            message_text = update.message.caption or ''
            file_id = update.message.audio.file_id
        elif update.message.sticker:
            message_type = 'sticker'
            message_text = update.message.sticker.emoji or ''
            file_id = update.message.sticker.file_id
        elif update.message.poll:
            message_type = 'poll'
            message_text = update.message.poll.question
        elif update.message.location:
            message_type = 'location'
            message_text = f'{update.message.location.latitude},{update.message.location.longitude}'
        else:
            message_type = 'other'
            message_text = '[Другой тип сообщения]'
        
        from_user = update.message.from_user.first_name if update.message.from_user else 'Unknown'
        message_date = update.message.date
        
        store_message_db(message_text, message_type, file_id, from_user, message_date.isoformat(), SOURCE_CHAT_ID)
        logger.info(f"Сохранено сообщение ({message_type}) от {from_user} в БД")

async def fetch_and_forward_messages(context: ContextTypes.DEFAULT_TYPE):
    try:
        logger.info("Начинаю пересылку сообщений за последние 7 дней...")
        
        if not SOURCE_CHAT_ID or not DESTINATION_CHAT_ID:
            logger.error("SOURCE_CHAT_ID или DESTINATION_CHAT_ID не установлены!")
            return
        
        seven_days_ago = datetime.now() - timedelta(days=7)
        messages_to_forward = get_messages_last_week(SOURCE_CHAT_ID)
        
        logger.info(f"Найдено сообщений за 7 дней: {len(messages_to_forward)}")
        
        if not messages_to_forward:
            logger.info("Нет сообщений для пересылки за последние 7 дней")
            try:
                await context.bot.send_message(
                    chat_id=DESTINATION_CHAT_ID,
                    text=f"📊 Отчет за неделю ({seven_days_ago.strftime('%d.%m.%Y')} - {datetime.now().strftime('%d.%m.%Y')})\n\n"
                         f"Нет новых сообщений за этот период."
                )
            except Exception as e:
                logger.error(f"Ошибка при отправке пустого отчета: {e}")
            return
        
        try:
            await context.bot.send_message(
                chat_id=DESTINATION_CHAT_ID,
                text=f"📊 Отчет за неделю ({seven_days_ago.strftime('%d.%m.%Y')} - {datetime.now().strftime('%d.%m.%Y')})\n\n"
                     f"Всего сообщений: {len(messages_to_forward)}\n"
                     f"━━━━━━━━━━━━━━━━"
            )
        except Exception as e:
            logger.error(f"Ошибка при отправке заголовка отчета: {e}")
            return
        
        success_count = 0
        for msg in messages_to_forward:
            try:
                header = f"👤 {msg['from_user']} | 🕐 {msg['date'].strftime('%d.%m.%Y %H:%M')}"
                
                if msg['type'] == 'text':
                    await context.bot.send_message(
                        chat_id=DESTINATION_CHAT_ID,
                        text=f"{header}\n💬 {msg['text']}"
                    )
                elif msg['type'] == 'photo' and msg['file_id']:
                    await context.bot.send_photo(
                        chat_id=DESTINATION_CHAT_ID,
                        photo=msg['file_id'],
                        caption=f"{header}\n{msg['text']}" if msg['text'] else header
                    )
                elif msg['type'] == 'video' and msg['file_id']:
                    await context.bot.send_video(
                        chat_id=DESTINATION_CHAT_ID,
                        video=msg['file_id'],
                        caption=f"{header}\n{msg['text']}" if msg['text'] else header
                    )
                elif msg['type'] == 'document' and msg['file_id']:
                    await context.bot.send_document(
                        chat_id=DESTINATION_CHAT_ID,
                        document=msg['file_id'],
                        caption=f"{header}\n{msg['text']}" if msg['text'] else header
                    )
                elif msg['type'] == 'voice' and msg['file_id']:
                    await context.bot.send_voice(
                        chat_id=DESTINATION_CHAT_ID,
                        voice=msg['file_id'],
                        caption=header
                    )
                elif msg['type'] == 'audio' and msg['file_id']:
                    await context.bot.send_audio(
                        chat_id=DESTINATION_CHAT_ID,
                        audio=msg['file_id'],
                        caption=f"{header}\n{msg['text']}" if msg['text'] else header
                    )
                elif msg['type'] == 'sticker' and msg['file_id']:
                    await context.bot.send_sticker(
                        chat_id=DESTINATION_CHAT_ID,
                        sticker=msg['file_id']
                    )
                    await context.bot.send_message(
                        chat_id=DESTINATION_CHAT_ID,
                        text=header
                    )
                elif msg['type'] == 'poll':
                    await context.bot.send_message(
                        chat_id=DESTINATION_CHAT_ID,
                        text=f"{header}\n📊 Опрос: {msg['text']}"
                    )
                elif msg['type'] == 'location':
                    coords = msg['text'].split(',')
                    if len(coords) == 2:
                        await context.bot.send_location(
                            chat_id=DESTINATION_CHAT_ID,
                            latitude=float(coords[0]),
                            longitude=float(coords[1])
                        )
                        await context.bot.send_message(
                            chat_id=DESTINATION_CHAT_ID,
                            text=header
                        )
                else:
                    await context.bot.send_message(
                        chat_id=DESTINATION_CHAT_ID,
                        text=f"{header}\n{msg['text']}"
                    )
                
                success_count += 1
                
            except Exception as e:
                logger.error(f"Ошибка при пересылке сообщения: {e}")
        
        logger.info(f"Успешно переслано {success_count} из {len(messages_to_forward)} сообщений")
        
        try:
            await context.bot.send_message(
                chat_id=DESTINATION_CHAT_ID,
                text=f"✅ Пересылка завершена: {success_count}/{len(messages_to_forward)} сообщений"
            )
        except Exception as e:
            logger.error(f"Ошибка при отправке итогового сообщения: {e}")
        
    except Exception as e:
        logger.error(f"Критическая ошибка при сборе и пересылке сообщений: {e}")
        try:
            await context.bot.send_message(
                chat_id=DESTINATION_CHAT_ID,
                text=f"❌ Критическая ошибка при пересылке сообщений:\n{str(e)}"
            )
        except:
            pass

async def forward_now(update, context):
    await update.message.reply_text("Начинаю пересылку сообщений за последние 7 дней...")
    await fetch_and_forward_messages(context)
    await update.message.reply_text("Проверьте целевой чат для результатов!")

async def post_init(application: Application):
    logger.info("Настройка еженедельной задачи...")
    
    job_queue = application.job_queue
    
    job_queue.run_daily(
        fetch_and_forward_messages,
        time=time(hour=19, minute=0),
        days=(4,),
        name='weekly_forward'
    )
    
    logger.info("Еженедельная задача настроена на каждую пятницу в 19:00")

def main():
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не установлен! Установите переменную окружения.")
        return
    
    if not SOURCE_CHAT_ID or not DESTINATION_CHAT_ID:
        logger.error("SOURCE_CHAT_ID или DESTINATION_CHAT_ID не установлены!")
        return
    
    init_database()
    
    logger.info("Запуск бота...")
    
    application = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("forward_now", forward_now))
    application.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, collect_message))
    
    logger.info("Бот успешно запущен и готов к работе!")
    logger.info(f"Исходный чат: {SOURCE_CHAT_ID}")
    logger.info(f"Целевой чат: {DESTINATION_CHAT_ID}")
    
    application.run_polling(allowed_updates=['message'])

if __name__ == '__main__':
    main()

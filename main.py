from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from config import BOT_TOKEN, DB_PATH
import asyncio
import sqlite3
import datetime
from typing import List, Tuple


bot = Bot(BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# Исправлено название состояния (но сохранена совместимость с БД)
class NoteState(StatesGroup):
    title = State()
    description = State()  # Исправлено название состояния (но в БД оставляем 'discription' для совместимости)
    edit_note_id = State()  # Для хранения ID редактируемой заметки


# Инициализация БД
db_conn = sqlite3.connect(DB_PATH, check_same_thread=False)
db_cursor = db_conn.cursor()

db_cursor.execute("""
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    discription TEXT NOT NULL,  -- Сохраняем оригинальное написание из ТЗ
    date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
db_conn.commit()


def get_main_menu() -> InlineKeyboardMarkup:
    """Создает главное меню с кнопками"""
    builder = InlineKeyboardBuilder()
    builder.button(text="📝 Мои заметки", callback_data="notes")
    builder.button(text="➕ Новая заметка", callback_data="new_note")
    builder.button(text="✏️ Редактировать", callback_data="edit_note")
    builder.button(text="❌ Удалить", callback_data="remove_note")
    builder.adjust(2)
    return builder.as_markup()


def get_notes_list(with_buttons: bool = False, prefix: str = "") -> Tuple[str, InlineKeyboardMarkup | None]:
    """Возвращает отформатированный список заметок и клавиатуру для выбора"""
    db_cursor.execute("SELECT id, title, strftime('%d.%m.%Y %H:%M', date) FROM notes ORDER BY date DESC")
    notes = db_cursor.fetchall()
    
    if not notes:
        return "📭 У вас пока нет заметок", None
    
    text = "Ваши заметки:\n\n"
    builder = InlineKeyboardBuilder()
    
    for idx, (note_id, title, date) in enumerate(notes, 1):
        text += f"{idx}. <b>{title}</b> ({date})\n"
        if with_buttons:
            builder.button(text=f"{idx}. {title[:20]}...", callback_data=f"{prefix}{note_id}")
    
    if with_buttons:
        builder.adjust(1)
        return text, builder.as_markup()
    return text, None


@dp.message(CommandStart())
async def start_bot(message: Message):
    await message.answer(
        "👋 Добро пожаловать в бот для заметок!\n\n"
        "Выберите действие:",
        reply_markup=get_main_menu()
    )


@dp.callback_query(F.data == "notes")
async def show_notes(callback: CallbackQuery):
    text, _ = get_notes_list()
    await callback.message.edit_text(text, reply_markup=get_main_menu(), parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "new_note")
async def start_add_note(callback: CallbackQuery, state: FSMContext):
    await state.set_state(NoteState.title)
    await callback.message.edit_text("✏️ Введите заголовок заметки:")
    await callback.answer()


@dp.message(NoteState.title)
async def process_title(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("❌ Заголовок не может быть пустым. Попробуйте еще раз:")
        return
    
    await state.update_data(title=message.text.strip())
    await state.set_state(NoteState.description)
    await message.answer("📝 Введите текст заметки:")


@dp.message(NoteState.description)
async def process_description(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("❌ Текст заметки не может быть пустым. Попробуйте еще раз:")
        return
    
    data = await state.get_data()
    title = data["title"]
    description = message.text.strip()
    created_at = datetime.datetime.now()
    
    # Сохраняем в БД (с оригинальным названием колонки 'discription')
    db_cursor.execute(
        "INSERT INTO notes (title, discription, date) VALUES (?, ?, ?)",
        (title, description, created_at)
    )
    db_conn.commit()
    
    await state.clear()
    await message.answer(
        f"✅ Заметка сохранена!\n\n<b>{title}</b>\n{description}",
        reply_markup=get_main_menu(),
        parse_mode="HTML"
    )


@dp.callback_query(F.data == "edit_note")
async def start_edit_note(callback: CallbackQuery):
    text, keyboard = get_notes_list(with_buttons=True, prefix="edit:")
    if keyboard:
        await callback.message.edit_text("✏️ Выберите заметку для редактирования:", reply_markup=keyboard)
    else:
        await callback.message.edit_text(text, reply_markup=get_main_menu())
    await callback.answer()


@dp.callback_query(F.data.startswith("edit:"))
async def process_edit_selection(callback: CallbackQuery, state: FSMContext):
    note_id = int(callback.data.split(":")[1])
    
    db_cursor.execute("SELECT title, discription FROM notes WHERE id = ?", (note_id,))
    note = db_cursor.fetchone()
    
    if not note:
        await callback.answer("❌ Заметка не найдена!", show_alert=True)
        return
    
    await state.update_data(edit_note_id=note_id, old_title=note[0])
    await state.set_state(NoteState.title)
    await callback.message.edit_text(
        f"✏️ Редактирование заметки:\nСтарый заголовок: <b>{note[0]}</b>\n\nВведите новый заголовок:",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "remove_note")
async def start_remove_note(callback: CallbackQuery):
    text, keyboard = get_notes_list(with_buttons=True, prefix="remove:")
    if keyboard:
        await callback.message.edit_text("❌ Выберите заметку для удаления:", reply_markup=keyboard)
    else:
        await callback.message.edit_text(text, reply_markup=get_main_menu())
    await callback.answer()


@dp.callback_query(F.data.startswith("remove:"))
async def confirm_remove(callback: CallbackQuery):
    note_id = int(callback.data.split(":")[1])
    
    db_cursor.execute("SELECT title FROM notes WHERE id = ?", (note_id,))
    note = db_cursor.fetchone()
    
    if not note:
        await callback.answer("❌ Заметка не найдена!", show_alert=True)
        return
    
    # Клавиатура подтверждения
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Да, удалить", callback_data=f"confirm_remove:{note_id}")
    builder.button(text="❌ Отмена", callback_data="notes")
    builder.adjust(2)
    
    await callback.message.edit_text(
        f"⚠️ Вы уверены, что хотите удалить заметку?\n\n<b>{note[0]}</b>",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("confirm_remove:"))
async def process_remove(callback: CallbackQuery):
    note_id = int(callback.data.split(":")[1])
    
    db_cursor.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    db_conn.commit()
    
    if db_cursor.rowcount > 0:
        await callback.message.edit_text("✅ Заметка удалена!", reply_markup=get_main_menu())
    else:
        await callback.message.edit_text("❌ Ошибка при удалении заметки", reply_markup=get_main_menu())
    await callback.answer()


# Обработчик отмены для любых состояний
@dp.message(Command("cancel"))
async def cancel_handler(message: Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is not None:
        await state.clear()
        await message.answer("❌ Действие отменено", reply_markup=get_main_menu())


# Обработчик для возврата в главное меню из любого состояния
@dp.callback_query(F.data == "main_menu")
async def back_to_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "Выберите действие:",
        reply_markup=get_main_menu()
    )
    await callback.answer()


# Закрытие соединения с БД при остановке бота
async def on_shutdown():
    db_conn.close()
    print("Соединение с БД закрыто")


async def main():
    # Добавляем обработчик отмены
    dp.message.register(cancel_handler, Command("cancel"))
    
    # Регистрируем обработчик для возврата в меню
    dp.callback_query.register(back_to_menu, F.data == "main_menu")
    
    # Добавляем обработку завершения работы
    dp.shutdown.register(on_shutdown)
    
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        db_conn.close()


if __name__ == "__main__":
    print("Бот запущен...")
    asyncio.run(main())
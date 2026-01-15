"""
КРИТИЧЕСКИЕ ИСПРАВЛЕНИЯ ДЛЯ ЗАПУСКА БОТА
Применяются в первую очередь перед запуском
"""


def apply_critical_fixes():
    """Применяет критические исправления к коду"""
    print("🔧 Применяю критические исправления...")

    # 1. Исправляем bot.py
    fix_bot_py()

    # 2. Исправляем logging_config.py
    fix_logging_config()

    # 3. Исправляем config.py
    fix_config_py()

    print("✅ Критические исправления применены")


def fix_bot_py():
    """Исправляет bot.py"""
    try:
        with open('bot.py', 'r', encoding='utf-8') as f:
            content = f.read()

        # Убираем несуществующий параметр market_worker
        old_line = "await dp.start_polling(bot, market_worker=worker)"
        new_line = "await dp.start_polling(bot)"

        if old_line in content:
            content = content.replace(old_line, new_line)
            with open('bot.py', 'w', encoding='utf-8') as f:
                f.write(content)
            print("✅ Исправлен bot.py: удален market_worker параметр")
    except Exception as e:
        print(f"❌ Ошибка при исправлении bot.py: {e}")


def fix_logging_config():
    """Исправляет logging_config.py"""
    try:
        with open('logging_config.py', 'r', encoding='utf-8') as f:
            content = f.read()

        # Заменяем UTC на timezone
        old_import = "from datetime import datetime, UTC"
        new_import = "from datetime import datetime, timezone"

        if old_import in content:
            content = content.replace(old_import, new_import)

        # Заменяем использование UTC
        content = content.replace("datetime.now(UTC)", "datetime.now(timezone.utc)")

        with open('logging_config.py', 'w', encoding='utf-8') as f:
            f.write(content)
        print("✅ Исправлен logging_config.py: замена UTC на timezone")
    except Exception as e:
        print(f"❌ Ошибка при исправлении logging_config.py: {e}")


def fix_config_py():
    """Исправляет config.py (убирает дублирование)"""
    try:
        with open('config.py', 'r', encoding='utf-8') as f:
            lines = f.readlines()

        # Находим и убираем дублирующийся model_config
        model_config_count = 0
        cleaned_lines = []
        skip_next = False

        for i, line in enumerate(lines):
            if 'model_config = SettingsConfigDict(' in line:
                model_config_count += 1
                if model_config_count == 2:  # Второй раз встречаем - пропускаем
                    skip_next = True
                    continue

            if skip_next:
                if line.strip() == ')':
                    skip_next = False
                continue

            cleaned_lines.append(line)

        with open('config.py', 'w', encoding='utf-8') as f:
            f.writelines(cleaned_lines)
        print("✅ Исправлен config.py: удалено дублирование model_config")
    except Exception as e:
        print(f"❌ Ошибка при исправлении config.py: {e}")


if __name__ == "__main__":
    apply_critical_fixes()
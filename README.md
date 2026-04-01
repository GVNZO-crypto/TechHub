# TechHub KG  
## Smart Commerce Platform Inside Telegram
[![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python)](https://www.python.org/) [![aiogram](https://img.shields.io/badge/aiogram-3.x-2CA5E0?logo=telegram)](https://docs.aiogram.dev/) [![SQLite](https://img.shields.io/badge/SQLite-lightgrey?logo=sqlite)](https://www.sqlite.org/index.html) [![PyQt6](https://img.shields.io/badge/PyQt6-Desktop-green)](https://doc.qt.io/qtforpython/) [![WebEngine](https://img.shields.io/badge/Qt_WebEngine-UI-black)](https://doc.qt.io/qtforpython/overviews/qtwebengine-overview.html) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT) 
[![Stars](https://img.shields.io/github/stars/GVNZO-crypto/TechHub?style=social)](https://github.com/GVNZO-crypto/TechHub/stargazers) [![Forks](https://img.shields.io/github/forks/GVNZO-crypto/TechHub?style=social)](https://github.com/GVNZO-crypto/TechHub/network) [![Issues](https://img.shields.io/github/issues/GVNZO-crypto/TechHub)](https://github.com/GVNZO-crypto/TechHub/issues) [![Last Commit](https://img.shields.io/github/last-commit/GVNZO-crypto/TechHub)](https://github.com/GVNZO-crypto/TechHub/commits) [![Repo Size](https://img.shields.io/github/repo-size/GVNZO-crypto/TechHub)](https://github.com/GVNZO-crypto/TechHub) [![Top Language](https://img.shields.io/github/languages/top/GVNZO-crypto/TechHub)](https://github.com/GVNZO-crypto/TechHub) [![Contributors](https://img.shields.io/github/contributors/GVNZO-crypto/TechHub)](https://github.com/GVNZO-crypto/TechHub/graphs/contributors)

# TechHub KG
Интегрированная платформа для продажи компьютерных комплектующих: Telegram-бот для клиентов + десктопная CRM-панель для управления бизнесом

## Обзор

TechHub KG объединяет витрину, продажи и администрирование в одной системе
Клиент взаимодействует через Telegram, а администратор управляет процессами через чат и desktop-интерфейс

Решение закрывает полный цикл:
каталог → выбор → покупка → аналитика → удержание пользователя.

## Клиентская часть (Telegram)

Пользователь получает полноценный e-commerce опыт прямо внутри Telegram:

* навигация по категориям и умный поиск
* подбор комплектующих под заданный бюджет
* детализированные карточки товаров
* отслеживание изменения цены
* корзина и оформление заказа
* история заказов и статусы
* ввод адреса вручную или через геолокацию
* система отзывов и рейтингов
* VIP-доступ с привилегиями
* реферальная программа с бонусами

## Администрирование

### Telegram-админка

Оперативное управление без выхода из мессенджера:

* обработка заказов
* управление товарами, ценами и остатками
* запуск флэш-акций
* массовые рассылки
* управление VIP и рефералами

### Desktop CRM (PyQt6 + WebEngine)

Полноценная панель управления:

* дашборд с ключевыми метриками
* канбан-доска заказов
* встроенная CRM-логика
* автоматизация процессов
* учет расходов
* мониторинг активности

## Автоматизация

Система работает не только в реальном времени, но и в фоне:

* ежедневная отчетность
* автоматическое завершение акций
* автопостинг в канал
* ранний доступ для VIP
* напоминания о завершении подписки

## Технологический стек

* Python 3.11+
* aiogram 3 (асинхронный Telegram-бот)
* SQLite / aiosqlite
* PyQt6 + WebEngine (desktop-интерфейс)
* requests

## Архитектура проекта

Проект разделен на независимые модули для удобства масштабирования:

```bash
.
├── main.py
├── config.py
├── techhub.db
├── bot/
├── admin_gui/
├── database/
├── handlers/
├── keyboards/
├── middlewares/
├── services/
└── utils/
```

Главная точка входа объединяет bot + GUI в одном процессе.

## Развертывание

### Установка окружения

```bash
python -m venv .venv
source .venv/bin/activate  # или .venv\Scripts\activate на Windows
pip install -r requirements.txt
```
### Конфигурация

Создайте `.env` на основе `.env.example`:

```env
BOT_TOKEN=...
ADMIN_ID=...
CHANNEL_ID=...
VIP_PRICE_1M=...
VIP_DISCOUNT=10
REFERRAL_BONUS=50
```
### Запуск

```bash
python main.py
```

После запуска:

* бот стартует в фоне
* открывается desktop-панель управления

## Команды

| Команда     | Назначение          |
| ----------- | ------------------- |
| /start      | запуск пользователя |
| /admin      | доступ к админке    |
| /ban        | блокировка          |
| /unban      | разблокировка       |
| /violations | нарушения           |
| /setqr      | обновление QR       |

## Безопасность

* `.env` не должен попадать в репозиторий
* токены и ключи хранятся только локально
* база с реальными данными не коммитится

## Позиционирование

TechHub KG - это не просто бот, а готовая инфраструктура для запуска и масштабирования магазина комплектующих с минимальными затратами на разработку
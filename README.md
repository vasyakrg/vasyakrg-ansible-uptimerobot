# Ansible UptimeRobot Module

Модуль Ansible для управления мониторами в UptimeRobot через API v3.

## Возможности

- ✅ **Создание мониторов** (`POST /monitors`)
- ✅ **Обновление мониторов** (`PATCH /monitors/{id}`)
- ✅ **Удаление мониторов** (`DELETE /monitors/{id}`)
- ✅ **Получение списка мониторов** (`GET /monitors`)
- ✅ **Декларативное управление** - сравнивает желаемое состояние с текущим
- ✅ **Идемпотентность** - безопасно для повторного запуска
- ✅ **Обработка rate limits** - кеширование и повторные попытки
- ✅ **Управление alert contacts** - правильный формат API v3
- ✅ **Поддержка всех параметров мониторов** - регионы, SSL, интервалы и т.д.

## Структура проекта

```
ansible-uptimerobot/
├── group_vars/
│   └── amega/
│       ├── uptimerobot_api_key.yml    # API ключ (зашифрован)
│       └── uptimerobot.yml            # Конфигурация мониторов
├── main.yml                           # Основной playbook
├── roles/
│   └── uptimerobot/
│       ├── library/
│       │   └── uptimerobot.py         # Python модуль
│       └── tasks/
│           └── main.yml               # Задачи роли
└── README.md                          # Документация
```

## Конфигурация

### API Ключ

Создайте файл `group_vars/amega/uptimerobot_api_key.yml`:

```yaml
---
uptimerobot_api_key: "your_api_key_here"
```

**Важно:** Файл должен быть зашифрован с помощью Ansible Vault.

### Конфигурация мониторов

Файл `group_vars/amega/uptimerobot.yml`:

```yaml
---
# Общие настройки по умолчанию для всех мониторов
uptimerobot_defaults:
  interval: 300
  domainExpirationReminder: true
  sslExpirationReminder: true
  checkSSLErrors: true
  region: "eu"                    # na|eu|as|oc
  httpMethodType: "GET"           # GET|HEAD
  alert_contacts: "1111111"       # ID контакта для уведомлений

# Список мониторов для управления
uptimerobot_targets:
  - { name: "example.com", url: "https://example.com" }
  - { name: "api.example.com", url: "https://api.example.com", region: "na" }
  - { name: "test.com", url: "https://test.com", alert_contacts: null }
```

## Параметры мониторов

| Параметр                   | Тип         | Описание                          | По умолчанию |
|----------------------------|-------------|-----------------------------------|--------------|
| `name`                     | string      | Имя монитора (friendlyName в API) | -            |
| `url`                      | string      | URL для мониторинга               | -            |
| `type`                     | string      | Тип монитора                      | `http`       |
| `interval`                 | integer     | Интервал проверки в секундах      | `300`        |
| `region`                   | string      | Регион мониторинга                | `na`         |
| `httpMethodType`           | string      | HTTP метод                        | `GET`        |
| `checkSSLErrors`           | boolean     | Проверять SSL ошибки              | `true`       |
| `sslExpirationReminder`    | boolean     | Напоминания об истечении SSL      | `true`       |
| `domainExpirationReminder` | boolean     | Напоминания об истечении домена   | `true`       |
| `alert_contacts`           | string/list | ID контактов для уведомлений      | `null`       |

### Регионы мониторинга

- `na` - Северная Америка
- `eu` - Европа
- `as` - Азия
- `oc` - Океания

## Использование

### Запуск playbook

```bash
# Обычный запуск
ansible-playbook main.yml --vault-password-file ~/.ssh/vault.key

# Проверка без изменений
ansible-playbook main.yml --vault-password-file ~/.ssh/vault.key --check

# Подробный вывод
ansible-playbook main.yml --vault-password-file ~/.ssh/vault.key -vvv
```

### Примеры конфигурации

#### Простой HTTP монитор
```yaml
- { name: "website.com", url: "https://website.com" }
```

#### Монитор с кастомными настройками
```yaml
- name: "api.example.com"
  url: "https://api.example.com"
  interval: 60
  region: "eu"
  httpMethodType: "POST"
  alert_contacts: "12345"
```

#### Монитор без уведомлений
```yaml
- name: "test.com"
  url: "https://test.com"
  alert_contacts: null
```

## API v3 Интеграция

Модуль использует официальный UptimeRobot API v3:

- **Аутентификация:** `Authorization: Bearer {api_key}`
- **Формат данных:** JSON
- **Rate limits:** Обработка 429 ошибок с повторными попытками
- **Alert Contacts:** Правильный формат `assignedAlertContacts`

### Пример payload для alert contacts

```json
{
  "assignedAlertContacts": [
    {
      "alertContactId": 1111111,
      "threshold": 0,
      "recurrence": 0
    }
  ]
}
```

## Обработка ошибок

### Rate Limits

Модуль автоматически обрабатывает rate limits:
- Кеширует GET запросы на 60 секунд
- Повторяет запросы при получении 429 ошибки
- Использует заголовок `Retry-After` для определения времени ожидания

### Ошибки API

- Логирует все ошибки API
- Продолжает работу с другими мониторами при ошибке одного
- Предоставляет подробную информацию об ошибках

## Идемпотентность

Модуль полностью идемпотентен:
- Сравнивает текущее состояние с желаемым
- Обновляет только изменившиеся параметры
- Не делает лишних API вызовов
- Безопасен для повторного запуска

## Разработка

### Структура модуля

```python
class UptimeRobotAPI:
    def get_monitors(self)           # Получение списка мониторов
    def create_monitor(self)         # Создание монитора
    def update_monitor(self)         # Обновление монитора
    def delete_monitor(self)         # Удаление монитора
    def assign_alert_contacts(self)  # Назначение alert contacts
```

### Кеширование

Встроенный класс `RequestCache` для оптимизации API вызовов:
- Кеширует GET запросы
- Уменьшает нагрузку на API
- Помогает с rate limits

## Лицензия

MIT License

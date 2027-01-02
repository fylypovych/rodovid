# Родовід — локальний генеалогічний модуль

Незалежний застосунок для дослідження роду. Не є офіційним модулем сторонніх програм і не використовує їхній брендинг. Працює на локальному комп'ютері через браузер. Потрібен Python 3.11+.

## Запуск

```sh
python app.py --data ./data
```

Відкрийте http://127.0.0.1:8765. Сховище SQLite та вкладення зберігаються у `data/`. Windows: `start.cmd`. Сервер навмисно прив'язаний тільки до localhost. Не виставляти у публічну мережу.

## Кілька незалежних родоводів на одному порту

Створіть локальний файл `trees.local.json` поряд з `app.py`:

```json
{
  "default": "main",
  "trees": {
    "main": {"title": "Основний родовід", "data": "data"},
    "research": {"title": "Окреме дослідження", "data": "data-research"}
  }
}
```

Запуск: `python app.py --trees trees.local.json` (або `start.cmd` / `start.sh`).
Відкрийте http://127.0.0.1:8765 та оберіть родовід у верхній панелі.
Посилання на конкретний проєкт: `/tree/research/`.
Усі дані, докази, вкладення, завдання, історія, імпорт і резервні копії
належать лише обраному родоводу. Кожен має власний каталог і SQLite;
перемикання не копіює й не об'єднує записи. API за адресою `/api/...`
зберігає сумісність і працює з типовим родоводом. Для конкретного
використовуйте `/tree/<id>/api/...`, список проєктів — `/api/trees`.
Ключі складаються з малих латинських літер, цифр, дефіса та підкреслення.
Окремий запуск `--data` без конфігурації, як і раніше, підтримується.

Для синхронізації з Нишпоркою кожна канонічна база має власний адаптер
`nysh_sync.py --project ... --data ... --watch`. Публікація коду не
публікує локальний реєстр, бази, резервні копії чи скани. Зберігайте
каталоги поза репозиторієм або в ігнорованих `data/`, `data-*/`.


## Принципи

- Редагування особи безпосередньо з дерева; окреме редагування сімейних зв'язків.
- Джерело — книга/справа з DGS, архівною сигнатурою, конфесією, роками і прямим посиланням. Журнал ділянок кадрів фіксує діапазон, ціль, статус і примітку. Негативний пошук стосується конкретної цілі, а не всіх записів на кадрі.
- Знахідки: дата/кадр/рядок, точне посилання, прикріплений скріншот, транскрипція, переклад, зв'язок з особою/сім'єю та статус достовірності. Прикріплюються лише корисні зображення.
- Завдання: окремий план досліджень із пріоритетом, станом, ціллю, діапазоном кадрів, посиланням та результатом. Можна створити завдання з картки особи, родини, джерела, журналу кадрів або доказу; зв’язки доступні в обидва боки. Завершення завдання не підтверджує доказ автоматично.
- GEDCOM: попередній перегляд імпорту, без автоматичного злиття осіб; експорт GEDCOM 5.5.1 UTF-8 з посиланнями на джерела. Повний ZIP-експорт додатково зберігає БД, вкладення, журнал, оригінальний GEDCOM імпорту і зміни.
- Синхронізація з наявною локальною генеалогічною системою — окремий опціональний адаптер; див. розділ нижче. Не вважаємо інтеграцію готовою до тестування на резервній копії реальних даних. Прямі зміни в сторонньому канонічному сховищі заборонені до цього тесту.
- API JSON для локальних агентів: `/api/persons`, `/api/families`, `/api/sources`, `/api/reviews`, `/api/evidence`, `/api/tasks`, `/api/search?q=...`, `/api/history`, `/api/backup`. Запис із перевіркою ревізій та журналом.

## Межі реалізації

Перша автономна версія; не замінює оригінальну генеалогічну базу. Повноцінний GEDCOM round-trip для довільних нестандартних тегів не гарантується; оригінальний імпорт зберігається. Усі сторонні облікові дані залишаються поза застосунком. Перед застосуванням до реального проєкту потрібне інтеграційне тестування з копією даних.

### CSV

Файл UTF-8 з комою як роздільником і заголовками. Мінімальний імпорт осіб: `name,birth,death,birth_place,death_place,sex,notes`. Власний багатотиповий CSV-експорт додатково містить `type,id`, родини, джерела, журнал кадрів, текст знахідок та завдання з переназначенням зв’язків. GEDCOM не переносить завдання; використовуйте CSV або ZIP. Списки в комірках кодуються JSON. При імпорті внутрішні ID перестворюються та взаємні посилання переназначаються. Бінарні вкладення не переносить CSV: для них використовуйте повну ZIP-копію. CSV може містити довільний текст; при відкритті в електронних таблицях використовуйте режим імпорту як текст.

### Відновлення повної копії

Зупиніть програму, розпакуйте копію в нову порожню папку та запустіть `python app.py --data /шлях/до/нової/папки`. Оригінальну папку не перезаписуйте до перевірки.

### Перевірка релізу

`python -m unittest discover -s tests -v` — створює тимчасові бази, не залишає жодних заповнених даних у репозиторії. Перша версія пройшла HTTP перевірки CRUD, валідації, вкладень та імпорту/експорту. [GitHub Actions](https://github.com/fylypovych/rodovid/actions/runs/53062343906) підтвердив п’ять модульних перевірок і наскрізний Chromium-тест створення/редагування карток, джерела, журналу кадрів і дерева. Адаптер синхронізації перевірено на окремій копії канонічного проєкту з нативною валідацією та перебудовою індексу.


## Local canonical-card synchronization (opt-in)

The optional adapter is local-only. It requires the absolute path of a marked
genealogy project and a separate, initially empty Rodovid data directory.
It uses the native application's installed Python environment to validate
staged canonical cards before publishing any card changes.

```sh
python nysh_sync.py --project "/path/to/new-project" --data "/path/to/rodovid-data" --nysh-python "/path/to/native/python"
python nysh_sync.py --project "/path/to/new-project" --data "/path/to/rodovid-data" --nysh-python "/path/to/native/python" --watch --interval 5
```

- The first run imports canonical people, families, sources, fact citations and
  structured Evidence/Review blocks in source notes. It refuses to guess identity
  matches against a populated Rodovid database. Source metadata is initially
  projected into the source form; original notes remain intact.
- Names, aliases (additions), sex, person notes, family relationships and source
  title/reference/URL/notes synchronize in both directions. Source and person
  notes retain their original content. Native fact values (dates, places,
  occupation, etc.) cannot be changed through this adapter: correct them with
  their citations in the canonical editor first, then sync. A concurrent change
  to the same field on both sides stops the process for review.
- Native citations and structured review/evidence blocks are append-only snapshots
  for convenience. They remain intact in the original cards; new Rodovid
  evidence/reviews and non-mapped fields are retained in a local
  `notes/rodovid_sync_records.json` sidecar and in Rodovid. They are **not**
  converted into native canonical citations. Attachment files remain in Rodovid's
  attachments directory. Existing hypothesis cards and their status are not
  modified and are not represented as native Rodovid cards.
- No automatic deletion or merging of identities. Unknown references, deletion
  of mapped cards, or changing the paired project path causes a conflict. New
  Rodovid people default to private when added to canon. Native validation and
  index regeneration run only when canonical cards change.
- Before a change, the adapter writes a versioned ZIP in `sync-backups/` with
  the prior database and canonical card bytes, plus a pending journal. On a
  detected error it attempts to restore only the bytes it wrote. A stale
  `nysh-sync.lock` or `nysh-sync.pending` means inspect backups and the running
  process before retrying; do not blindly delete them. Keep these private, and
  back up the attachments directory separately. Monitor the process output:
  a conflict exits with code 2 and a diagnostic message; it never silently
  picks one conflicting value.
- All database and source material must remain local/private. Do not copy
  canonical cards or sidecars into a public source-code repository.

Run the unit tests using `python -m unittest discover -s tests -v`.

# School Visitor Log Management System

Django application implementing the workflow in `School_Visitor_Log_System_Whole_Concept.pdf`: locate or register a non-student visitor, record their purpose and destination, monitor their arrival, record departure, and retain searchable history.

## Run locally

Use Python 3.12 or newer. In PowerShell from this directory:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py createsuperuser
.\venv\Scripts\python.exe manage.py runserver
```

Open http://127.0.0.1:8000/. Existing installations can use their existing accounts. Administrators manage destinations at http://127.0.0.1:8000/offices/ before visitors are registered. Office names and locations are configured by the school rather than populated with fictional records.

## Accounts and responsibilities

Visitors do not have accounts. Administrators create personal accounts for authorized school personnel through **Management > Accounts** (`/users/`). Account creation is private; there is no public sign-up.

The initial account is created with `createsuperuser`. Sign in with it, then create named Administrator and Security personnel / Authorized staff accounts in the VSLog interface. Use a staff account for everyday guard-desk work, and a named administrator account for account, office and report management. The initial system account is protected from role changes, deactivation and password reset in the website; maintain it with Django's management commands if needed.

| Role | Daily use | Additional access |
| --- | --- | --- |
| Security personnel / Authorized staff | Overview, record arrivals, active visitors/time-out, visit history and visitor directory | None |
| Administrator | All staff tools | Analytics & reports, account management and office management |
| Visitor | Provides information to authorized personnel | No login |

Navigation is grouped into **Daily Work**, **Visitor Records** and administrator-only **Management**. Administrators create accounts, edit names and roles, reset passwords, and deactivate/reactivate accounts through VSLog. Administrators cannot deactivate or demote their own account. Accounts are deactivated rather than deleted so recorded-by attribution remains intact. Passwords are validated and hashed using Django authentication; resetting a password invalidates other existing sessions for that account.

The implementation maps the two roles to Django's existing account flags: Administrator uses `is_staff=True`; Security personnel uses `is_staff=False`. Accounts created in VSLog never receive superuser privileges. Role checks run on every management and analytics route. The former `/admin/` route is not exposed; no day-to-day user needs Django Admin or a database tool. All edits use purpose-built forms and CSRF-protected POST requests. Arrival, profile, account, password and office saves show a review confirmation before submission. Keep Editing or Escape preserves the entered data; passwords are never displayed in the confirmation. Activation, deactivation and office removal use dedicated confirmation pages without a second prompt. Success messages appear after successful writes; search and reporting filters apply immediately.

## Daily workflow

1. Sign in with an authorized account.
2. Open **Record arrival**. Search for a returning visitor by name or contact and choose **Use profile**, or fill in a new profile.
3. Enter the required identity/contact/address/type information, purpose and destination. The person to visit is optional. Selecting **Other** as the visitor type reveals a required field for its specific description (up to 100 characters). The description appears in visitor lists and is restored for returning visitors; reports continue to group these profiles under **Other**. Destinations are selected from the administrator-maintained office dropdown.
4. Choose **Record time-in**, review the confirmation summary, and confirm the arrival. The server supplies the arrival time and recording user. A visitor already inside cannot be registered again until departure is recorded.
5. Search **Active Visitors**, choose **Time Out**, and confirm the visitor name and destination when they leave. Filters and pagination remain in place after departure. Repeating this action preserves the original departure time.
6. Use **Visitor History** and, for administrators, **Analytics & reports** to filter by name/contact/purpose/person, arrival date range, visitor type, destination and status. History includes arrival, departure and the recording user; pagination retains filters. A separate departure-date filter supports the dashboard Completed Today link. Active Visitors omits status and departure filters and distinguishes no matches from an empty campus.

All timestamps and date-based summaries use **Asia/Manila**. The dashboard includes today's arrivals, currently inside, today's departures, this month's arrivals, a selectable seven-day or thirty-day activity chart, all-time visitor type distribution, recent visits and top destinations. Counts represent visits, so a returning visitor can contribute multiple visits. The desktop website includes visitor-history search, sidebar navigation, clickable statistics, recent visits before charts, and compact arrival/departure shortcuts. The interface follows the project maroon/gold/cream palette. Manrope is bundled locally in four weights under `visitors/static/visitors/fonts/`, with its SIL Open Font License included. The typography and component refinements live in `ui.css`: consistent heading/body/control sizes, clearer table hierarchy, compact expandable filters, a two-column arrival form on wider desktops, and accessible validation feedback. Password visibility controls reset to hidden when a page is restored, and save summaries exclude sensitive fields even when a password is revealed.

**Visitor Directory** (`/visitors/`) provides profile lookup, editing and a Record Arrival action. Registration separates visitor information from visit details and identifies the selected returning visitor. Phone formatting is normalized (for example, `0917 123 4567` and `+63 917 123 4567` use the same stored number).

Visits retain the visitor name, contact, address and type recorded at arrival. Profile edits affect future arrivals, while history, dashboard type counts and reports use the saved visit details. Migration `0004` backfills old visits using the profile information currently available; it cannot recover changes made before this migration. Existing profiles are normalized without merging or deleting them.

Visitors and offices referenced by visits cannot be deleted. Visits are created and completed through the daily workflow. Offices with visits cannot be removed; unused offices can be removed after confirmation in the Offices screen.


## Analytics & reports

Administrators open `/reports/` for a filtered analytics dashboard. It defaults to the last 30 arrival dates, with Today, 7 days, 30 days and All time presets. Custom dates and advanced visitor/status/destination filters apply to every metric, chart, insight and the View Matching Visits link.

Metrics distinguish total visits from unique visitor profiles, completed visits and their completion rate, and visits still inside from the selected arrival cohort. Charts show arrival activity, visitor type shares and leading destinations; insights show average completed-visit duration, the busiest arrival day and the leading office. Arrival buckets adapt from daily to weekly/monthly/yearly for longer periods, including zero-count buckets. Exact arrival values are available in an expandable table and bars have keyboard-accessible count labels. Charts use local HTML/CSS and require no CDN or external analytics service.

Reports use saved historical visitor types. Duration averages include only completed visits with a valid departure at or after arrival. Empty and invalid filter results display explicit feedback. All-time filtering includes all recorded arrivals; other filters remain active when switching date presets.

## MySQL

MySQL is the proposed database. The project supports it through environment variables; SQLite remains the local development fallback so the existing local database continues to work. Create an empty MySQL database using `utf8mb4` and an account authorized for that database, then set these variables in the same PowerShell session used to run Django:

```powershell
$env:USE_MYSQL = '1'
$env:DB_NAME = 'vslog_db'
$env:DB_USER = 'your_database_user'
$env:DB_PASSWORD = 'your_database_password'
$env:DB_HOST = '127.0.0.1'
$env:DB_PORT = '3306'
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py createsuperuser
.\venv\Scripts\python.exe manage.py runserver
```

Setting these variables selects a separate database; it does not copy existing SQLite records into MySQL. Back up existing data before a database transfer. MySQL timezone tables must be loaded for Django's timezone-aware date filtering and trend aggregation (for example using the MySQL `mysql_tzinfo_to_sql` utility or the vendor-provided timezone table data).

## Verification

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test visitors
```

The tests cover registration, returning-visitor reuse, validation, duplicate arrivals, departure recording, filters/report totals, Philippine date boundaries, pagination, authentication, administrative access, CSRF protection and record preservation.

The application is a browser-based Django website. It does not use an install flow, service worker or offline synchronization.

### Environment configuration

Local development defaults to `DJANGO_DEBUG=1` and localhost hosts. A private `.local-secret-key` is generated once and excluded from Git; local sessions survive restarts. Set `DJANGO_SECRET_KEY` to supply your own key.

For an HTTPS deployment, set `DJANGO_DEBUG=0`, a private `DJANGO_SECRET_KEY`, and comma-separated `DJANGO_ALLOWED_HOSTS` (without URL schemes). Production mode requires the key and hosts, enables secure session/CSRF cookies and HTTPS redirection, and sets HSTS. Serve collected assets from `STATIC_ROOT` after running `manage.py collectstatic`. Configure HTTPS at the hosting layer before enabling production mode. Proxy-specific settings must match the actual trusted hosting setup.

```powershell
$env:DJANGO_DEBUG = '0'
$env:DJANGO_SECRET_KEY = 'supply-a-private-random-key'
$env:DJANGO_ALLOWED_HOSTS = 'visitors.example.edu'
.\venv\Scripts\python.exe manage.py check --deploy
```

The default configuration is for local development. Bootstrap and Bootstrap Icons are served from `visitors/static/visitors/vendor/`, so the interface does not require a CDN connection. Deployment requires environment-specific security and hosting configuration. Hardware access control, student attendance, visitor accounts and automated identity verification are outside the concept's scope.

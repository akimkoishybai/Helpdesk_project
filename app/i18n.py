LANGS = [("kk", "ҚАЗ"), ("ru", "РУС"), ("en", "ENG")]
DEFAULT_LANG = "kk"

TEXTS = {
    "brand.sub":        {"kk": "Желілік қолдау орталығы", "ru": "Центр сетевой поддержки", "en": "Network support centre"},
    "nav.home":         {"kk": "Басты бет", "ru": "Главная", "en": "Home"},
    "nav.my_tickets":   {"kk": "Менің өтінімдерім", "ru": "Мои заявки", "en": "My requests"},
    "nav.all_tickets":  {"kk": "Барлық өтінімдер", "ru": "Все заявки", "en": "All requests"},
    "nav.new":          {"kk": "Жаңа өтінім", "ru": "Новая заявка", "en": "New request"},
    "nav.kb":           {"kk": "Шешімдер базасы", "ru": "База решений", "en": "Knowledge base"},
    "nav.stats":        {"kk": "Статистика", "ru": "Статистика", "en": "Statistics"},
    "nav.users":        {"kk": "Қолданушылар", "ru": "Пользователи", "en": "Users"},
    "nav.logs":         {"kk": "Журнал", "ru": "Журнал", "en": "Logs"},
    "nav.profile":      {"kk": "Профиль", "ru": "Профиль", "en": "Profile"},
    "nav.logout":       {"kk": "Шығу", "ru": "Выйти", "en": "Log out"},
    "auth.kicker":      {"kk": "Жұмысыңызды бастаңыз", "ru": "Начните работу", "en": "Get started"},
    "nav.menu":         {"kk": "Мәзірді ашу", "ru": "Открыть меню", "en": "Open menu"},
    "theme.to_dark":    {"kk": "Қараңғы режимге ауысу", "ru": "Тёмная тема", "en": "Switch to dark theme"},
    "theme.to_light":   {"kk": "Ашық режимге ауысу", "ru": "Светлая тема", "en": "Switch to light theme"},
    "lang.label":       {"kk": "Тіл", "ru": "Язык", "en": "Language"},

    "auth.login_title":  {"kk": "Жүйеге кіру", "ru": "Вход в систему", "en": "Sign in"},
    "auth.login_user":   {"kk": "Логин немесе email", "ru": "Логин или email", "en": "Username or email"},
    "auth.password":     {"kk": "Құпиясөз", "ru": "Пароль", "en": "Password"},
    "auth.login_btn":    {"kk": "Кіру", "ru": "Войти", "en": "Sign in"},
    "auth.no_account":   {"kk": "Аккаунтыңыз жоқ па?", "ru": "Нет аккаунта?", "en": "No account yet?"},
    "auth.register":     {"kk": "Тіркелу", "ru": "Регистрация", "en": "Register"},
    "auth.forgot":       {"kk": "Құпиясөзді ұмыттыңыз ба?", "ru": "Забыли пароль?", "en": "Forgot password?"},
    "auth.show_pw":      {"kk": "Құпиясөзді көрсету", "ru": "Показать пароль", "en": "Show password"},

    "forgot.title":      {"kk": "Құпиясөзді қалпына келтіру", "ru": "Восстановление пароля", "en": "Reset password"},
    "forgot.hint":       {"kk": "Тіркелген email мекенжайыңызды енгізіңіз. Егер аккаунт табылса, қалпына келтіру сілтемесі жіберіледі.",
                          "ru": "Введите email, указанный при регистрации. Если аккаунт найден, мы отправим ссылку для сброса.",
                          "en": "Enter the email you registered with. If an account exists, a reset link will be sent."},
    "forgot.send":       {"kk": "Сілтеме жіберу", "ru": "Отправить ссылку", "en": "Send link"},
    "forgot.sent":       {"kk": "Егер бұл email тіркелген болса, қалпына келтіру сілтемесі жіберілді.",
                          "ru": "Если этот email зарегистрирован, ссылка для сброса отправлена.",
                          "en": "If this email is registered, a reset link has been sent."},
    "reset.title":       {"kk": "Жаңа құпиясөз орнату", "ru": "Новый пароль", "en": "Set a new password"},
    "reset.new":         {"kk": "Жаңа құпиясөз", "ru": "Новый пароль", "en": "New password"},
    "reset.confirm":     {"kk": "Растау", "ru": "Повтор пароля", "en": "Confirm password"},
    "reset.save":        {"kk": "Құпиясөзді сақтау", "ru": "Сохранить пароль", "en": "Save password"},
    "reset.invalid":     {"kk": "Сілтеме жарамсыз немесе мерзімі өткен. Қайтадан сұраңыз.",
                          "ru": "Ссылка недействительна или устарела. Запросите новую.",
                          "en": "This link is invalid or has expired. Please request a new one."},
    "reset.done":        {"kk": "Құпиясөз жаңартылды. Енді кіре аласыз.",
                          "ru": "Пароль обновлён. Теперь можно войти.",
                          "en": "Password updated. You can sign in now."},

    "profile.title":     {"kk": "Профиль", "ru": "Профиль", "en": "Profile"},
    "profile.personal":  {"kk": "Жеке деректер", "ru": "Личные данные", "en": "Personal details"},
    "profile.full_name": {"kk": "Аты-жөні", "ru": "ФИО", "en": "Full name"},
    "profile.department":{"kk": "Бөлім", "ru": "Отдел", "en": "Department"},
    "profile.phone":     {"kk": "Телефон", "ru": "Телефон", "en": "Phone"},
    "profile.avatar":    {"kk": "Аватар", "ru": "Аватар", "en": "Avatar"},
    "profile.avatar_hint": {"kk": "PNG, JPG немесе WEBP, 2 МБ-қа дейін", "ru": "PNG, JPG или WEBP, до 2 МБ", "en": "PNG, JPG or WEBP, up to 2 MB"},
    "profile.upload":    {"kk": "Аватарды жүктеу", "ru": "Загрузить аватар", "en": "Upload avatar"},
    "profile.remove_avatar": {"kk": "Аватарды жою", "ru": "Удалить аватар", "en": "Remove avatar"},
    "profile.save":      {"kk": "Сақтау", "ru": "Сохранить", "en": "Save"},
    "profile.change_pw": {"kk": "Құпиясөзді өзгерту", "ru": "Смена пароля", "en": "Change password"},
    "profile.current_pw":{"kk": "Ағымдағы құпиясөз", "ru": "Текущий пароль", "en": "Current password"},
    "profile.new_pw":    {"kk": "Жаңа құпиясөз", "ru": "Новый пароль", "en": "New password"},
    "profile.change":    {"kk": "Өзгерту", "ru": "Изменить", "en": "Change"},

    "dash.hello":        {"kk": "Сәлем, {name}", "ru": "Здравствуйте, {name}", "en": "Hello, {name}"},
    "dash.total":        {"kk": "Барлығы", "ru": "Всего", "en": "Total"},
    "dash.new":          {"kk": "Жаңа", "ru": "Новые", "en": "New"},
    "dash.in_progress":  {"kk": "Орындалуда", "ru": "В работе", "en": "In progress"},
    "dash.resolved":     {"kk": "Шешілді", "ru": "Решено", "en": "Resolved"},
    "dash.overdue":      {"kk": "Мерзімі өткен", "ru": "Просрочено", "en": "Overdue"},
    "dash.mine":         {"kk": "Маған тағайындалған", "ru": "Назначено мне", "en": "Assigned to me"},
    "dash.recent":       {"kk": "Соңғы өтінімдер", "ru": "Последние заявки", "en": "Recent requests"},
    "dash.by_status":    {"kk": "Статус бойынша", "ru": "По статусам", "en": "By status"},
    "dash.last14":       {"kk": "Соңғы 14 күнде құрылған өтінімдер", "ru": "Заявки за последние 14 дней", "en": "Requests created in the last 14 days"},
    "dash.all_link":     {"kk": "Барлығы", "ru": "Все", "en": "All"},
}


def get_lang(request_cookies):
    code = request_cookies.get("lang", DEFAULT_LANG)
    return code if code in {c for c, _ in LANGS} else DEFAULT_LANG


def translate(key, lang, **kwargs):
    entry = TEXTS.get(key)
    if entry is None:
        return key
    text = entry.get(lang) or entry.get(DEFAULT_LANG) or key
    return text.format(**kwargs) if kwargs else text

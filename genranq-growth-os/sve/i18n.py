"""Interface localisation for the application shell (navigation, sign-in, onboarding labels and common actions).

Scope is deliberately explicit: shell strings are translated; audit findings, rule text and generated reports keep their
own language handling (reports are multilingual through the report locale). Missing keys fall back to English.
Right-to-left locales set dir="rtl"; the stylesheet uses logical properties so layouts mirror.
"""

from __future__ import annotations

from jinja2 import pass_context

LOCALES = {"en": ("English", "ltr"), "es": ("Español", "ltr"), "fr": ("Français", "ltr"), "ar": ("العربية", "rtl")}

MESSAGES: dict[str, dict[str, str]] = {
    "es": {
        "Overview": "Resumen",
        "Audits": "Auditorías",
        "AI visibility": "Visibilidad en IA",
        "Content": "Contenido",
        "Reports": "Informes",
        "Delivery": "Entrega",
        "Tools": "Herramientas",
        "All features": "Todas las funciones",
        "Settings": "Configuración",
        "Activity": "Actividad",
        "Help": "Ayuda",
        "Sign in": "Iniciar sesión",
        "Sign out": "Cerrar sesión",
        "Sign up": "Registrarse",
        "Email": "Correo electrónico",
        "Password": "Contraseña",
        "Website": "Sitio web",
        "Switch website": "Cambiar de sitio",
        "Add website": "Añadir sitio web",
        "Needs attention": "Requiere atención",
        "Account & security": "Cuenta y seguridad",
        "Language": "Idioma",
        "Save": "Guardar",
        "Search": "Buscar",
        "Forgot password?": "¿Olvidó su contraseña?",
        "Create an account": "Crear una cuenta",
        "Workspace": "Espacio de trabajo",
        "Findings": "Hallazgos",
        "Evidence": "Evidencia",
        "Verify fix": "Verificar corrección",
        "Score from": "Puntuación del",
        "Free SEO tools": "Herramientas SEO gratuitas",
    },
    "fr": {
        "Overview": "Vue d'ensemble",
        "Audits": "Audits",
        "AI visibility": "Visibilité IA",
        "Content": "Contenu",
        "Reports": "Rapports",
        "Delivery": "Livraison",
        "Tools": "Outils",
        "All features": "Toutes les fonctions",
        "Settings": "Paramètres",
        "Activity": "Activité",
        "Help": "Aide",
        "Sign in": "Connexion",
        "Sign out": "Déconnexion",
        "Sign up": "Créer un compte",
        "Email": "E-mail",
        "Password": "Mot de passe",
        "Website": "Site web",
        "Switch website": "Changer de site",
        "Add website": "Ajouter un site",
        "Needs attention": "À traiter",
        "Account & security": "Compte et sécurité",
        "Language": "Langue",
        "Save": "Enregistrer",
        "Search": "Rechercher",
        "Forgot password?": "Mot de passe oublié ?",
        "Create an account": "Créer un compte",
        "Workspace": "Espace de travail",
        "Findings": "Constats",
        "Evidence": "Preuves",
        "Verify fix": "Vérifier la correction",
        "Score from": "Score du",
        "Free SEO tools": "Outils SEO gratuits",
    },
    "ar": {
        "Overview": "نظرة عامة",
        "Audits": "التدقيق",
        "AI visibility": "الظهور في الذكاء الاصطناعي",
        "Content": "المحتوى",
        "Reports": "التقارير",
        "Delivery": "التنفيذ",
        "Tools": "الأدوات",
        "All features": "كل الميزات",
        "Settings": "الإعدادات",
        "Activity": "النشاط",
        "Help": "المساعدة",
        "Sign in": "تسجيل الدخول",
        "Sign out": "تسجيل الخروج",
        "Sign up": "إنشاء حساب",
        "Email": "البريد الإلكتروني",
        "Password": "كلمة المرور",
        "Website": "الموقع",
        "Switch website": "تبديل الموقع",
        "Add website": "إضافة موقع",
        "Needs attention": "يتطلب الانتباه",
        "Account & security": "الحساب والأمان",
        "Language": "اللغة",
        "Save": "حفظ",
        "Search": "بحث",
        "Forgot password?": "نسيت كلمة المرور؟",
        "Create an account": "إنشاء حساب",
        "Workspace": "مساحة العمل",
        "Findings": "النتائج",
        "Evidence": "الأدلة",
        "Verify fix": "التحقق من الإصلاح",
        "Score from": "النتيجة بتاريخ",
        "Free SEO tools": "أدوات SEO مجانية",
    },
}


def resolve(user, cookie: str | None) -> str:
    loc = cookie or getattr(user, "locale", None) or "en"  # the last explicit choice (cookie) wins
    return loc if loc in LOCALES else "en"


def direction(locale: str) -> str:
    return LOCALES.get(locale, LOCALES["en"])[1]


def translate(locale: str, text: str) -> str:
    return MESSAGES.get(locale, {}).get(text, text)


@pass_context
def t(context, text: str) -> str:
    return translate(context.get("locale", "en"), text)

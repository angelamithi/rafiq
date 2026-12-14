"""Central configuration. Every secret comes from the .env file on the VPS
(or real environment variables). Nothing secret is ever hard-coded."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- General ---
    app_env: str = Field("development", description="development | production | test")
    log_level: str = "INFO"
    public_base_url: str = "https://example.com"

    # Process messages in the Redis-backed worker (production). If false, the web
    # process handles them in a background task (simple local development).
    use_queue: bool = True
    max_webhook_body_bytes: int = 512_000

    # --- Storage ---
    database_url: str = "sqlite+aiosqlite:///./rafiq_dev.db"
    redis_url: str = "redis://localhost:6379/0"

    # --- WhatsApp Cloud API ---
    whatsapp_enabled: bool = False
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_api_version: str = "v23.0"
    # Pre-approved "utility" template for visa reminders (needed to message users
    # more than 24h after their last message). Empty = WhatsApp reminders off.
    whatsapp_visa_template: str = ""
    whatsapp_departure_template: str = ""   # approved template for "you fly in N days" reminders
    whatsapp_arrival_template: str = ""     # approved template for "finish your residence visa" reminders
    whatsapp_pay_template: str = ""         # approved template for monthly "did you get your salary?" check-ins
    # AI intent understanding for messages the rules don't recognise (picks a topic only).
    intent_ai_enabled: bool = True
    intent_ai_per_day: int = 50

    # --- Judges' web demo (/demo) ---
    demo_enabled: bool = False
    demo_access_code: str = ""      # given to judges in the submission; at least 12 characters

    # --- "Do it for me" tasks ---
    tasks_enabled: bool = True
    fx_url: str = "https://open.er-api.com/v6/latest/AED"   # host must be in app/modules/tasks/rates.py ALLOWED_HOSTS
    # Voice notes (Language & Voice): transcribed and translated to English by the doc model (Gemini).
    translate_enabled: bool = True          # reply in the worker's language (needs the AI; English if unavailable)
    translate_per_day: int = 80
    translate_timeout_seconds: int = 12
    voice_enabled: bool = True
    voice_max_bytes: int = 3_000_000
    voice_max_seconds: int = 180
    voice_per_day: int = 30
    # Rule Monitor: weekly checks of official sources; alerts go to this Telegram chat (team only).
    rule_monitor_enabled: bool = True
    admin_telegram_chat_id: str = ""
    whatsapp_social_template: str = ""      # approved template for the opt-in weekly "how was your week?" check-in
    whatsapp_vault_template: str = ""       # "Do it for me": a saved document is about to expire
    whatsapp_rate_template: str = ""        # "Do it for me": exchange-rate alert reached
    whatsapp_case_template: str = ""        # dispute case follow-up check-in
    whatsapp_brief_template: str = ""       # weekly Life Manager brief
    whatsapp_reminder_template: str = ""    # reminders the user asked for (rent, appointments, interviews, savings)
    whatsapp_sos_template: str = ""         # "Do it for me": SOS to a trusted contact (outside the 24 h window)
    whatsapp_public_number: str = ""        # e.g. 9715XXXXXXXX, for wa.me invite links (digits only)
    whatsapp_template_language: str = "en"

    # --- Telegram (development channel) ---
    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""         # without @, for t.me invite links
    telegram_webhook_secret: str = ""

    # --- AI model: Google Gemini (key in GOOGLE_API_KEY). Rules still work if it's off. ---
    llm_enabled: bool = False
    llm_main_model: str = "google_genai:gemini-3.7-flash"
    llm_doc_model: str = ""            # optional separate model for reading photos/PDFs; empty = main model
    llm_timeout_seconds: int = 20
    llm_doc_timeout_seconds: int = 45
    # Gemini 3 "thinking" depth. Lower = faster replies. minimal | low | medium | high ; empty = model default
    llm_thinking_level: str = "low"
    intent_thinking_level: str = "low"       # picking 1 label needs little thinking ("minimal" isn't supported by every Gemini model)
    intent_timeout_seconds: int = 10

    # --- Photos and PDFs ---
    media_max_bytes: int = 10_000_000  # 10 MB
    pdf_max_pages: int = 5

    # --- AI cost and operations ---
    # Prices in US dollars per million tokens. Set them from Google's Gemini pricing page for your model.
    llm_price_input_per_million: float = 0.50
    llm_price_output_per_million: float = 3.00
    # Fully loaded cost per successful task (Masterclass 3): monthly fixed costs Rafiq carries.
    # Estimates unless replaced with real bills; shown labelled on /ops and the Impact tab.
    hosting_monthly_usd: float = 12.0          # Rafiq's share of the VPS (KES 4,640/month shared by ~3 apps)
    team_check_hours_monthly: float = 2.0      # team time reviewing /ops, alerts and rule changes
    team_hour_usd: float = 10.0                # value of one hour of that time
    whatsapp_template_usd: float = 0.0157      # Meta's UAE utility template rate, per delivered message
    whatsapp_service_usd: float = 0.0157       # Meta's UAE rate for replies, charged again from 1 Oct 2026
    whatsapp_service_free_monthly: int = 1000  # free replies per number per month
    whatsapp_replies_per_task: float = 2.0     # estimate: messages Rafiq sends per WhatsApp task
    ai_daily_budget_usd: float = 5.0        # whole service; when reached, Rafiq answers with rules only until midnight UTC
    ops_password: str = ""                  # opens /ops (HTTP Basic, user "ops"); empty = page off
    ops_alert_telegram_chat_id: str = ""    # Telegram chat for error/budget alerts; empty = ADMIN_TELEGRAM_CHAT_ID
    ai_failure_alert_threshold: int = 5     # AI failures in a day before an alert

    # --- Security ---
    field_encryption_key: str = ""  # Fernet key: python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
    id_hash_pepper: str = ""        # long random string: python -c "import secrets;print(secrets.token_urlsafe(48))"
    rate_limit_per_minute: int = 20
    worker_max_jobs: int = 20           # messages one worker handles at the same time
    db_pool_size: int = 22              # >= worker_max_jobs, so jobs never wait for a connection
    db_max_overflow: int = 8
    rate_limit_per_day: int = 300
    max_message_chars: int = 4000   # WhatsApp allows 4096; job offers can be long
    guard_strikes_before_cooldown: int = 3
    guard_cooldown_minutes: int = 30

    # --- Privacy ---
    privacy_policy_version: str = "2026-11-30.1"  # v14: + 24-hour encrypted chat memory
    data_retention_days_inactive: int = 365
    # Shown on the public /privacy page (needed for the Meta app to go Live).
    privacy_operator: str = "the Afrivance AI team"
    privacy_contact_email: str = ""          # e.g. privacy@afrivance.ai; empty = the page says to message Rafiq
    privacy_updated: str = "30 November 2026"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def _check_production_secrets(self) -> "Settings":
        if self.app_env == "production":
            missing = [
                name
                for name in ("field_encryption_key", "id_hash_pepper")
                if not getattr(self, name)
            ]
            if self.whatsapp_enabled:
                missing += [
                    n
                    for n in (
                        "whatsapp_access_token",
                        "whatsapp_phone_number_id",
                        "whatsapp_verify_token",
                        "whatsapp_app_secret",
                    )
                    if not getattr(self, n)
                ]
            if self.telegram_enabled:
                missing += [
                    n for n in ("telegram_bot_token", "telegram_webhook_secret") if not getattr(self, n)
                ]
            if missing:
                raise ValueError(f"Missing required settings in .env: {', '.join(missing)}")
            if len(self.id_hash_pepper) < 32:
                raise ValueError("ID_HASH_PEPPER must be at least 32 characters")
            if self.demo_enabled and len(self.demo_access_code) < 12:
                raise ValueError("DEMO_ACCESS_CODE must be at least 12 characters when DEMO_ENABLED=true")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

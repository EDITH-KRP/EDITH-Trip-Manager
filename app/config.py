from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "EDITH-TRIP MANAGER"
    environment: str = "development"
    api_prefix: str = "/api/v1"
    secret_key: str = "DEFAULT_REPLACE_WITH_A_LONG_RANDOM_SECRET_KEY_FOR_JWT_SIGNING"
    access_token_expire_minutes: int = 10080

    # Supabase / PostgreSQL Connection
    # For Render/cloud IPv4 hosts, use Supabase Session Pooler URI copied from Dashboard -> Connect -> Session pooler:
    # postgresql://postgres.[REF]:[PASSWORD]@aws-[0|1]-[REGION].pooler.supabase.com:5432/postgres
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_db_url: str = ""
    database_url: str = ""
    local_db_path: str = "data/edith.db"

    # Default bootstrap administrator
    admin_name: str = "Prajwal"
    admin_email: str = "prajwal@edith.travel"
    admin_password: str = "Prajwal784"

    frontend_origin: str = "http://127.0.0.1:5500"
    app_url: str = ""
    render_external_url: str = ""
    keep_alive_enabled: bool = True
    web_concurrency: int = 2

    # AI Planner & Receipt Vision (Optional - built-in Safar engine works without keys)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Notification / SMS / WhatsApp / Telegram Gateways
    # Providers: "auto", "textbee" (free Android SIM), "smsgate" (free Android SIM), "telegram" (free bot), "fast2sms", "simulation"
    sms_enabled: bool = False
    sms_provider: str = "auto"
    textbee_api_key: str = ""
    textbee_device_id: str = ""
    sms_gate_username: str = ""
    sms_gate_password: str = ""
    sms_gate_url: str = "https://api.sms-gate.app/3rdparty/v1/messages"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    sms_gateway_url: str = "https://www.fast2sms.com/dev/bulkV2"
    sms_gateway_api_key: str = ""
    sms_sender_id: str = "EDTTRP"
    sms_entity_id: str = ""

    # Cloudflare Zero Trust / Access (Optional in dev, enable in cloud prod)
    cloudflare_access_enabled: bool = False
    cloudflare_access_aud: str = ""
    cloudflare_access_team: str = ""

    # Delivery webhook authentication secret (optional, fail-closed when unset)
    webhook_secret: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()

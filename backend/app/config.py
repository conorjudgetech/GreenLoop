import os

DEFAULT_JWT_SECRET = "greenloop-local-development-secret"


def model_names(order: str) -> list[str]:
    return [name.strip() for name in order.split(",") if name.strip()]


# See also: https://12factor.net/config
class Settings:
    def __init__(self, env: dict[str, str] | None = None) -> None:
        e = os.environ if env is None else env
        self.env = e.get("ENV", "development")
        self.demo_mode = e.get("DEMO_MODE", "false").lower() == "true"
        self.demo_careless_seller = e.get("DEMO_CARELESS_SELLER", "false").lower() == "true"
        self.database_url = e.get("DATABASE_URL", "sqlite:///./greenloop.db")
        self.jwt_secret = e.get("JWT_SECRET", DEFAULT_JWT_SECRET)
        self.public_url = e.get("PUBLIC_URL", "http://localhost:5301").rstrip("/")
        self.cors_origins = e.get("CORS_ORIGINS", "http://localhost:5301").split(",")
        self.web_dir = e.get("WEB_DIR", "")
        self.device_key = e.get("DEVICE_KEY", "")
        self.google_client_id = e.get("GOOGLE_CLIENT_ID", "")
        self.google_client_secret = e.get("GOOGLE_CLIENT_SECRET", "")
        self.microsoft_client_id = e.get("MICROSOFT_CLIENT_ID", "")
        self.microsoft_client_secret = e.get("MICROSOFT_CLIENT_SECRET", "")
        self.operator_emails = {
            x.strip().lower() for x in e.get("OPERATOR_EMAILS", "").split(",") if x.strip()
        }
        self.reset_key = e.get("RESET_KEY", "")
        # Source: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#bcrypt
        self.bcrypt_rounds = int(e.get("BCRYPT_ROUNDS", "12"))
        self.passkeys = e.get("PASSKEYS", "optional")
        self.geocoder_url = e.get("GEOCODER_URL", "https://photon.komoot.io").rstrip("/")

        self.ai_mode = e.get("AI_MODE", "simulated")
        self.ai_read_order = e.get("AI_READ_ORDER", "azure,gemini")
        self.ai_move_order = e.get("AI_MOVE_ORDER", "azure,gemini")
        self.azure_openai_endpoint = e.get("AZURE_OPENAI_ENDPOINT", "")
        self.azure_openai_deployment = e.get("AZURE_OPENAI_DEPLOYMENT", "")
        self.azure_openai_key = e.get("AZURE_OPENAI_KEY", "")
        self.gemini_api_key = e.get("GEMINI_API_KEY", "")

        self.payments_mode = e.get("PAYMENTS_MODE", "simulated")
        self.stripe_secret_key = e.get("STRIPE_SECRET_KEY", "")
        self.stripe_webhook_secret = e.get("STRIPE_WEBHOOK_SECRET", "")

        self.square_mode = e.get("SQUARE_MODE") or "simulated"
        self.square_app_id = e.get("SQUARE_APP_ID", "")
        self.square_app_secret = e.get("SQUARE_APP_SECRET", "")
        self.square_base_url = e.get("SQUARE_BASE_URL", "https://connect.squareupsandbox.com")
        self.gophr_api_key = e.get("GOPHR_API_KEY", "")

        self.smtp_host = e.get("SMTP_HOST", "")
        # Source: https://www.rfc-editor.org/rfc/rfc8314#section-3.3
        self.smtp_port = int(e.get("SMTP_PORT") or "587")
        self.smtp_user = e.get("SMTP_USER", "")
        self.smtp_password = e.get("SMTP_PASSWORD", "")
        self.mail_from = e.get("MAIL_FROM") or "GreenLoop <hello@greenloop.ie>"

    def modes(self) -> dict[str, str]:
        return {"ai": self.ai_mode, "payments": self.payments_mode, "square": self.square_mode}

    def ai_ready(self, name: str) -> bool:
        if name == "azure":
            return bool(self.azure_openai_endpoint and self.azure_openai_deployment)
        return name == "gemini" and bool(self.gemini_api_key)

    # See also: https://12factor.net/config
    def ai_problems(self) -> list[str]:
        found, missing = [], False
        for setting, order in (
            ("AI_READ_ORDER", self.ai_read_order),
            ("AI_MOVE_ORDER", self.ai_move_order),
        ):
            names = model_names(order)
            if not names or any(name not in ("azure", "gemini") for name in names):
                found.append(f"{setting} must list azure, gemini or both.")
            elif not any(self.ai_ready(name) for name in names):
                missing = True
        if missing:
            found.append(
                "AI_MODE=live needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT, "
                "or GEMINI_API_KEY."
            )
        return found

    def problems(self) -> list[str]:
        found = []
        real = {"ai": "live", "payments": "stripe", "square": "live"}
        for name, value in self.modes().items():
            if value not in ("simulated", real[name]):
                found.append(f"{name.upper()}_MODE must be simulated or {real[name]}.")
        if self.passkeys not in ("optional", "required"):
            found.append("PASSKEYS must be optional or required.")
        if self.ai_mode == "live":
            found += self.ai_problems()
        if self.payments_mode == "stripe" and not (
            self.stripe_secret_key and self.stripe_webhook_secret
        ):
            found.append("PAYMENTS_MODE=stripe needs STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET.")
        if self.square_mode == "live" and not (self.square_app_id and self.square_app_secret):
            found.append("SQUARE_MODE=live needs SQUARE_APP_ID and SQUARE_APP_SECRET.")
        if self.env == "production":
            # Source: https://www.rfc-editor.org/rfc/rfc7518#section-3.2
            if self.jwt_secret == DEFAULT_JWT_SECRET or len(self.jwt_secret) < 32:
                found.append("Production needs its own JWT_SECRET of at least 32 characters.")
            if self.payments_mode == "simulated" and not self.demo_mode:
                found.append("Production refuses simulated payments unless DEMO_MODE=true.")
        return found


settings = Settings()

import os

DEFAULT_JWT_SECRET = "greenloop-local-development-secret"


# See also: https://12factor.net/config
class Settings:
    def __init__(self, env: dict[str, str] | None = None) -> None:
        e = os.environ if env is None else env
        self.env = e.get("ENV", "development")
        self.database_url = e.get("DATABASE_URL", "sqlite:///./greenloop.db")
        self.jwt_secret = e.get("JWT_SECRET", DEFAULT_JWT_SECRET)
        self.cors_origins = e.get("CORS_ORIGINS", "http://localhost:5301").split(",")
        # Source: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#bcrypt
        self.bcrypt_rounds = int(e.get("BCRYPT_ROUNDS", "12"))
        self.upload_dir = e.get("UPLOAD_DIR", "uploads")

    def problems(self) -> list[str]:
        found = []
        if self.env == "production":
            # Source: https://www.rfc-editor.org/rfc/rfc7518#section-3.2
            if self.jwt_secret == DEFAULT_JWT_SECRET or len(self.jwt_secret) < 32:
                found.append("Production needs its own JWT_SECRET of at least 32 characters.")
        return found


settings = Settings()

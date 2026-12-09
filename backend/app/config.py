from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings

DEV_JWT_SECRET = "greenloop-local-development-secret"


class Settings(BaseSettings):
    env: str = "development"
    database_url: str = "sqlite:///./greenloop.db"
    # Source: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#bcrypt
    bcrypt_rounds: int = 12
    jwt_secret: str = DEV_JWT_SECRET
    upload_dir: str = "uploads"

    # Source: https://www.rfc-editor.org/rfc/rfc7518#section-3.2
    @model_validator(mode="after")
    def production_needs_its_own_secret(self) -> Self:
        if self.env == "production" and (
            self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32
        ):
            raise ValueError("Set your own JWT_SECRET of at least 32 characters")
        return self


settings = Settings()

from pydantic_settings import BaseSettings

DEV_JWT_SECRET = "greenloop-local-development-secret"


class Settings(BaseSettings):
    database_url: str = "sqlite:///./greenloop.db"
    # Source: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#bcrypt
    bcrypt_rounds: int = 12
    jwt_secret: str = DEV_JWT_SECRET


settings = Settings()

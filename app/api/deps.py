"""FastAPI endpoint dependencies."""

from typing import Annotated, Generator
from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import get_db

# Type-annotated dependency for database session injection
SessionDep = Annotated[Session, Depends(get_db)]

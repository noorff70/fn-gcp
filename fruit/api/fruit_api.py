from fastapi import APIRouter, Depends
from fruit.repositories.fruit_repository import SQLiteFruitRepository
from fruit.services.fruit_service import FruitService
import os
from fruit.config.settings import settings
from fruit.repositories.mysql_fruit_repository import MySQLFruitRepository

router = APIRouter()


def get_service():
    if settings.DB_BACKEND == "mysql":
        repo = MySQLFruitRepository()
    else:
        repo = SQLiteFruitRepository(settings.DATABASE_URL)
    return FruitService(repo)

@router.get("/fruits")
def get_fruits(repo = Depends(get_service)):
    return repo.get_all_fruits()

@router.get("/fruits-with-types")
def get_fruits_with_types(repo = Depends(get_service)):
    return repo.get_fruits_with_types()


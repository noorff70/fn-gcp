import json
from fastapi import APIRouter, Depends, HTTPException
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

def log_event(severity, event, message, **fields):
    # One JSON object per line: Cloud Logging turns it into jsonPayload
    print(json.dumps({"severity": severity, "event": event, "message": message, **fields}), flush=True)

@router.get("/fruits/{name}")
def get_fruit(name: str, service=Depends(get_service)):
    for fruit in service.get_all_fruits():
        if fruit.fruit_name.lower() == name.lower():
            return fruit
    log_event("WARNING", "fruit_not_found", f"No fruit named {name}", fruit=name)
    raise HTTPException(status_code=404, detail="Fruit not found")

# Only for the Day 13 alert test: off unless ENABLE_DEBUG=true
@router.get("/debug/error")
def debug_error():
    if os.getenv("ENABLE_DEBUG") != "true":
        raise HTTPException(status_code=404)
    raise RuntimeError("Forced error for the Day 13 alert")
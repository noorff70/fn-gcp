from fruit.models.fruit import Fruit
from fruit.models.fruit_type import FruitType
from fruit.models.fruit_with_type import FruitWithType
from fruit.repositories.mysql_db import mysql_cursor


class MySQLFruitRepository:

    def get_all_fruits(self) -> list[Fruit]:
        with mysql_cursor() as cur:
            cur.execute("SELECT fruit_id, fruit_name FROM fruit ORDER BY fruit_id")
            return [Fruit(fruit_id=r["fruit_id"], fruit_name=r["fruit_name"]) for r in cur.fetchall()]

    def get_fruits_with_types(self) -> list[FruitWithType]:
        with mysql_cursor() as cur:
            cur.execute("""
                SELECT f.fruit_id, f.fruit_name, ft.fruit_type_id, ft.fruit_type_name
                FROM fruit f
                LEFT JOIN fruit_type ft ON f.fruit_id = ft.fruit_id
            """)
            rows = cur.fetchall()

        fruits_map = {}
        for r in rows:
            if r["fruit_id"] not in fruits_map:
                fruits_map[r["fruit_id"]] = FruitWithType(
                    fruit=Fruit(fruit_id=r["fruit_id"], fruit_name=r["fruit_name"]),
                    types=[],
                )
            if r["fruit_type_id"] is not None:
                fruits_map[r["fruit_id"]].types.append(
                    FruitType(fruit_type_id=r["fruit_type_id"], fruit_type_name=r["fruit_type_name"])
                )
        return list(fruits_map.values())
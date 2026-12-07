from fruit.models.location import Location
from fruit.repositories.mysql_db import mysql_cursor


class MySQLLocationRepository:

    def get_all_locations(self) -> list[Location]:
        with mysql_cursor() as cur:
            cur.execute("SELECT location_id, location_name FROM location ORDER BY location_id")
            return [Location(location_id=r["location_id"], location_name=r["location_name"]) for r in cur.fetchall()]
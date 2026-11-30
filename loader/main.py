"""fruit-loader: Cloud Run function (2nd gen) triggered by Eventarc when an object
is created or overwritten in gs://fn-fruits-uploads
(event type google.cloud.storage.object.v1.finalized).

It reads the uploaded CSV and logs each row. Anything printed to stdout ends up
in Cloud Logging. Week 4 can change this to insert the rows into Cloud SQL.
"""
import csv
import io

import functions_framework
from google.cloud import storage

# Created once per instance and reused across events (avoids reconnecting each time).
client = storage.Client()


@functions_framework.cloud_event
def on_upload(cloud_event):
    data = cloud_event.data
    bucket_name = data["bucket"]
    name = data["name"]
    generation = data.get("generation")

    print(f"event id={cloud_event['id']} type={cloud_event['type']} object=gs://{bucket_name}/{name}#{generation}")

    if not name.lower().endswith(".csv"):
        print(f"skip: {name} is not a .csv file")
        return

    # Read exactly the generation that fired the event, even if it has been overwritten since.
    blob = client.bucket(bucket_name).blob(name, generation=int(generation) if generation else None)
    text = blob.download_as_text()

    rows = list(csv.DictReader(io.StringIO(text)))
    print(f"{name}: {len(rows)} rows")
    for row in rows:
        print(f"row: {row}")

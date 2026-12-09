import argparse
import csv
import getpass
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from email_validator import validate_email
from sqlalchemy import select

from app.core.db import session
from app.core.security import hash_password, valid_password
from app.models import Dataset, Pipeline, ProcessingJob, User, ValidationRule, Workspace, WorkspaceMember
from app.services import jobs, storage
from app.services.pipelines import PipelineInput, enqueue, set_pipeline
from app.services.processing import configured_rules

sample_names = ("Avery Cole", "Samira Nair", "Jordan Kim", "Morgan Shaw", "Taylor Ali", "Robin Garcia")
workspace_name = "DataForge synthetic demo"


def samples():
    customers = [{
        "customer_id": index, "name": sample_names[(index - 1) % len(sample_names)],
        "email": f"customer-{index}@example.com" if index % 9 else "invalid-email",
        "region": ("APAC", "EMEA", "AMER")[index % 3],
    } for index in range(1, 49)]
    products = [{"product_id": index, "name": f"Demo {item}", "category": category, "price": price}
                for index, (item, category, price) in enumerate([
                    ("Dock", "Electronics", 79), ("Stand", "Office", 39), ("Keyboard", "Electronics", 55),
                    ("Notebook", "Office", 8), ("Lamp", "Home", 29), ("Bottle", "Home", 14),
                ], 1)]
    sales = [{"order_id": index, "customer_id": (index % 48) + 1,
              "product_id": products[index % 6]["product_id"], "quantity": (index % 5) + 1,
              "price": products[index % 6]["price"], "category": products[index % 6]["category"]}
             for index in range(1, 201)]
    transactions = [{"transaction_id": index, "order_id": 1 + index % 200,
                     "paid_at": f"2026-10-{(index % 28) + 1:02d}",
                     "amount": (index * 7) % 215 + 10, "currency": "USD" if index % 13 else ""}
                    for index in range(1, 151)]
    return {"customers": customers + [customers[3]], "products": products, "sales": sales,
            "transactions": transactions}


def add_dataset(workspace_id, name, rows):
    key = storage.key_for("csv")
    with TemporaryDirectory() as temporary:
        path = Path(temporary) / key
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        storage.put(key, path)
        size = path.stat().st_size
    with session() as db:
        item = Dataset(
            workspace_id=workspace_id, name=f"Synthetic {name}", filename=f"synthetic-{name}.csv",
            format="csv", storage_key=key, size_bytes=size,
        )
        db.add(item)
        db.flush()
        job = jobs.submit(db, workspace_id, "ingest", f"Inspect synthetic {name}", {"dataset_id": str(item.id)})
        db.commit()
    ensure_success(job.id)
    return item.id


def ensure_success(job_id):
    jobs.execute(job_id)
    with session() as db:
        job = db.get(ProcessingJob, job_id)
        if job.status != "success":
            raise RuntimeError(job.error or "Demo job failed")


def seed(email, password):
    with session() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(name="Demo Engineer", email=email, password_hash=hash_password(password))
            db.add(user)
            db.flush()
        elif not valid_password(password, user.password_hash):
            raise ValueError("Existing account password did not match")
        existing = db.scalar(select(Workspace).join(WorkspaceMember).where(
            WorkspaceMember.user_id == user.id, Workspace.name == workspace_name,
        ))
        if existing:
            print("Synthetic demo workspace already exists")
            return
        workspace = Workspace(name=workspace_name)
        db.add(workspace)
        db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="Owner"))
        db.commit()

    datasets = {name: add_dataset(workspace.id, name, rows) for name, rows in samples().items()}
    with session() as db:
        queued = []
        for name, column, kind in [("customers", "email", "email"), ("transactions", "currency", "required")]:
            dataset_id = datasets[name]
            db.add(ValidationRule(
                workspace_id=workspace.id, dataset_id=dataset_id, column=column, kind=kind, config={},
            ))
            db.flush()
            rule = [item.model_dump() for item in configured_rules(db, workspace.id, dataset_id)]
            queued.append(jobs.submit(db, workspace.id, "validate", f"Validate synthetic {name}", {
                "dataset_id": str(dataset_id), "rules": rule,
            }).id)

        definitions = [
            ("Synthetic sales revenue", "sales", "transformation", {"operations": [
                {"type": "calculate", "config": {"target": "revenue", "expression": "quantity * price"}}
            ]}),
            ("Synthetic customer quality gate", "customers", "validation", {"reject_errors": True}),
        ]
        for name, dataset, kind, config in definitions:
            data = PipelineInput.model_validate({
                "name": name, "description": "Built from synthetic demonstration data",
                "workflow": {
                    "nodes": [
                        {"id": "input", "type": "source", "x": 0, "config": {"dataset_id": str(datasets[dataset])}},
                        {"id": "process", "type": kind, "x": 220, "config": config},
                        {"id": "output", "type": "destination", "x": 440, "config": {"name": f"{name} output"}},
                    ],
                    "edges": [{"source": "input", "target": "process"}, {"source": "process", "target": "output"}],
                },
            })
            pipeline = Pipeline(workspace_id=workspace.id, name=data.name, workflow=data.workflow.model_dump())
            db.add(pipeline)
            set_pipeline(db, pipeline, data, workspace.id)
            queued.append(enqueue(db, pipeline, "demo").job_id)
        db.commit()
    for job_id in queued:
        jobs.execute(job_id)
    print(f"Seeded {workspace_name} for {email}")


def main():
    parser = argparse.ArgumentParser(description="Seed a workspace with synthetic DataForge data.")
    parser.add_argument("--email", default="demo@example.com")
    args = parser.parse_args()
    email = validate_email(args.email, check_deliverability=False).normalized.lower()
    password = os.getenv("DEMO_PASSWORD") or getpass.getpass("Demo account password (12+ characters): ")
    if not 12 <= len(password) <= 256:
        parser.error("Use a demo password between 12 and 256 characters")
    seed(email, password)


if __name__ == "__main__":
    main()

"""Exercise dependency planning with reflected PostgreSQL constraints."""

import pytest
from sqlalchemy import URL, Connection

from datacraft.database.connection import connect_readonly
from datacraft.database.converter import to_database_schema
from datacraft.database.inspector import inspect_schema
from datacraft.dependencies.graph import DependencyCycleError, insertion_order

pytestmark = pytest.mark.integration


def test_order_shop_tables_after_disconnecting(shop_url: URL) -> None:
    with connect_readonly(shop_url) as connection:
        metadata = inspect_schema(connection)

    assert connection.closed
    assert insertion_order(to_database_schema(metadata)) == (
        "products",
        "users",
        "orders",
        "order_items",
    )


def test_report_cycle_with_postgresql_constraint_names(
    admin_connection: Connection,
) -> None:
    conn = admin_connection
    conn.exec_driver_sql("""
        CREATE TABLE public.departments (
            id integer PRIMARY KEY,
            manager_id integer NOT NULL
        )
    """)
    conn.exec_driver_sql("""
        CREATE TABLE public.employees (
            id integer PRIMARY KEY,
            department_id integer NOT NULL
                CONSTRAINT department_fk REFERENCES public.departments(id)
        )
    """)
    conn.exec_driver_sql("""
        ALTER TABLE public.departments ADD CONSTRAINT manager_fk
            FOREIGN KEY (manager_id) REFERENCES public.employees(id)
    """)
    conn.exec_driver_sql(
        "GRANT SELECT ON public.departments, public.employees TO datacraft"
    )
    conn.exec_driver_sql("SET LOCAL ROLE datacraft")

    schema = to_database_schema(inspect_schema(conn))
    with pytest.raises(DependencyCycleError) as error:
        insertion_order(schema)
    assert error.value.cycle == ("departments", "employees", "departments")
    assert "department_fk" in str(error.value)
    assert "manager_fk" in str(error.value)

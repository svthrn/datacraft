\set ON_ERROR_STOP on

BEGIN READ ONLY;

DO $check$
DECLARE
    target regclass;
BEGIN
    IF current_database() <> 'datacraft_dev' OR current_user <> 'datacraft' THEN
        RAISE EXCEPTION 'Expected datacraft on datacraft_dev';
    END IF;

    FOREACH target IN ARRAY ARRAY[
        'public.users'::regclass,
        'public.products'::regclass,
        'public.orders'::regclass,
        'public.order_items'::regclass
    ] LOOP
        IF NOT has_table_privilege(target, 'SELECT')
           OR has_table_privilege(target, 'INSERT, UPDATE, DELETE, TRUNCATE') THEN
            RAISE EXCEPTION 'Expected read-only access to %', target;
        END IF;
    END LOOP;
END
$check$;

SELECT current_database(), current_user, current_setting('server_version') AS version;
SELECT 'users' AS relation, count(*) AS rows FROM public.users
UNION ALL SELECT 'products', count(*) FROM public.products
UNION ALL SELECT 'orders', count(*) FROM public.orders
UNION ALL SELECT 'order_items', count(*) FROM public.order_items;

COMMIT;

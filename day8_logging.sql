-- День 8. Выполнять администратором MySQL после настройки учетных записей.
-- SET PERSIST сохраняет значения при перезапуске без остановки работающего сервера.
-- Error Log остается файловым; его записи доступны через performance_schema.error_log.
SET PERSIST log_output = 'TABLE,FILE';
SET PERSIST general_log = ON;
SET PERSIST slow_query_log = ON;
SET PERSIST long_query_time = 1;

CREATE DATABASE IF NOT EXISTS technoservice_ops
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE OR REPLACE SQL SECURITY DEFINER VIEW technoservice_ops.v_log_dml AS
SELECT event_time, user_host, thread_id, server_id,
       CONVERT(argument USING utf8mb4) AS sql_text
FROM mysql.general_log
WHERE command_type = 'Query'
  AND REGEXP_LIKE(TRIM(CONVERT(argument USING utf8mb4)),
      '^(SELECT|INSERT|UPDATE|DELETE)([[:space:]]|$)', 'i');

CREATE OR REPLACE SQL SECURITY DEFINER VIEW technoservice_ops.v_log_ddl AS
SELECT event_time, user_host, thread_id, server_id,
       CONVERT(argument USING utf8mb4) AS sql_text
FROM mysql.general_log
WHERE command_type = 'Query'
  AND REGEXP_LIKE(TRIM(CONVERT(argument USING utf8mb4)),
      '^(DROP|CREATE|ALTER|GRANT|REVOKE)([[:space:]]|$)', 'i');

GRANT SELECT ON technoservice_ops.* TO 'technoservice_admin'@'localhost';

-- Проверка:
SHOW GLOBAL VARIABLES WHERE Variable_name IN
  ('general_log','slow_query_log','log_output','log_error','log_bin','long_query_time');
SELECT * FROM technoservice_ops.v_log_dml ORDER BY event_time DESC LIMIT 10;
SELECT * FROM technoservice_ops.v_log_ddl ORDER BY event_time DESC LIMIT 10;
SELECT LOGGED,PRIO,ERROR_CODE,SUBSYSTEM,DATA
FROM performance_schema.error_log ORDER BY LOGGED DESC LIMIT 10;

-- Однократная проверка рабочего сценария на вымышленных учебных данных.
-- Запускать после technoservice_repair_d1d2.sql в MySQL Workbench.
-- Учетные записи здесь не пригодны для входа: хеши необходимо задать в приложении.
USE technoservice_repair_d1d2;

INSERT INTO app_user(full_name, login, password_hash, role_code)
VALUES ('Мария Тестовая', 'demo_manager_2026', '!SET_IN_APPLICATION', 'manager'),
       ('Иван Мастеровой', 'demo_specialist_2026', '!SET_IN_APPLICATION', 'specialist');
INSERT INTO client(full_name, email) VALUES ('Анна Клиентова', 'demo.client@example.invalid');
INSERT INTO equipment(client_id, equipment_type, model, serial_number)
VALUES (LAST_INSERT_ID(), 'Принтер', 'Учебная модель', 'DEMO-SN-2026-001');
INSERT INTO fault_type(name) VALUES ('Не включается');

SET @demo_client_id = (SELECT client_id FROM client WHERE email = 'demo.client@example.invalid');
SET @demo_equipment_id = (SELECT equipment_id FROM equipment WHERE serial_number = 'DEMO-SN-2026-001');
SET @demo_fault_id = (SELECT fault_type_id FROM fault_type WHERE name = 'Не включается');
SET @demo_manager_id = (SELECT user_id FROM app_user WHERE login = 'demo_manager_2026');
SET @demo_specialist_id = (SELECT user_id FROM app_user WHERE login = 'demo_specialist_2026');

CALL sp_create_request('DEMO-2026-001', @demo_client_id, @demo_equipment_id,
                       @demo_fault_id, 'Принтер не запускается', 'normal',
                       DATE_ADD(NOW(), INTERVAL 1 DAY));
SET @demo_request_id = (SELECT request_id FROM repair_request WHERE request_number = 'DEMO-2026-001');
CALL sp_assign_specialist(@demo_request_id, @demo_specialist_id, @demo_manager_id, 'primary');
CALL sp_change_status(@demo_request_id, 'in_progress');
INSERT INTO request_comment(request_id, author_id, comment_text)
VALUES (@demo_request_id, @demo_specialist_id, 'Проверен блок питания.');
CALL sp_extend_deadline(@demo_request_id, @demo_manager_id,
                        DATE_ADD(NOW(), INTERVAL 2 DAY),
                        'Ожидание запасной части', NOW(), 'Учебное согласование DEMO-001');
INSERT INTO repair_work(request_id, specialist_id, work_description,
                        failure_cause, minutes_spent, labor_cost)
VALUES (@demo_request_id, @demo_specialist_id,
        'Заменен блок питания, выполнена проверка', 'Неисправность блока питания', 90, 1500.00);
INSERT INTO part_usage(work_id, part_name, quantity, unit_cost)
VALUES (LAST_INSERT_ID(), 'Блок питания', 1, 1200.00);
CALL sp_change_status(@demo_request_id, 'done');
INSERT INTO service_feedback(request_id, client_id, rating, comment_text)
VALUES (@demo_request_id, @demo_client_id, 5, 'Учебный отзыв');

SELECT request_number, status_code, completed_at, primary_specialist
FROM v_request_register WHERE request_id = @demo_request_id;
SELECT * FROM v_service_statistics;
SELECT * FROM v_fault_statistics WHERE fault_type_id = @demo_fault_id;
SELECT COUNT(*) AS status_events FROM status_history WHERE request_id = @demo_request_id;
SELECT COUNT(*) AS notifications FROM notification WHERE request_id = @demo_request_id;
SELECT COUNT(*) AS extensions FROM deadline_extension WHERE request_id = @demo_request_id;

-- ООО «Техносервис». База данных учета заявок на ремонт оборудования.
-- MySQL 8.0. Выполнить целиком в MySQL Workbench (File > Open SQL Script, затем Ctrl+Shift+Enter).
-- Повторный запуск сохраняет данные; представления, процедуры и триггеры обновляются.

CREATE DATABASE IF NOT EXISTS technoservice_repair_d1d2
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE technoservice_repair_d1d2;

CREATE TABLE IF NOT EXISTS app_user (
  user_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  full_name VARCHAR(150) NOT NULL,
  login VARCHAR(80) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role_code ENUM('admin','manager','specialist') NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS client (
  client_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  full_name VARCHAR(150) NOT NULL,
  email VARCHAR(254) NULL,
  phone VARCHAR(32) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_client_contact CHECK (email IS NOT NULL OR phone IS NOT NULL)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS equipment (
  equipment_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  client_id BIGINT UNSIGNED NOT NULL,
  equipment_type VARCHAR(100) NOT NULL,
  model VARCHAR(120) NOT NULL,
  serial_number VARCHAR(120) NOT NULL UNIQUE,
  CONSTRAINT fk_equipment_client FOREIGN KEY (client_id) REFERENCES client(client_id),
  INDEX ix_equipment_client (client_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS fault_type (
  fault_type_id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL UNIQUE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS repair_request (
  request_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_number VARCHAR(30) NOT NULL UNIQUE,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  client_id BIGINT UNSIGNED NOT NULL,
  equipment_id BIGINT UNSIGNED NOT NULL,
  fault_type_id SMALLINT UNSIGNED NOT NULL,
  problem_description TEXT NOT NULL,
  priority ENUM('low','normal','high','critical') NOT NULL DEFAULT 'normal',
  status_code ENUM('pending','in_progress','done') NOT NULL DEFAULT 'pending',
  due_at DATETIME NULL,
  completed_at DATETIME NULL,
  CONSTRAINT fk_request_client FOREIGN KEY (client_id) REFERENCES client(client_id),
  CONSTRAINT fk_request_equipment FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id),
  CONSTRAINT fk_request_fault FOREIGN KEY (fault_type_id) REFERENCES fault_type(fault_type_id),
  CONSTRAINT chk_request_description CHECK (CHAR_LENGTH(TRIM(problem_description)) > 0),
  CONSTRAINT chk_request_due CHECK (due_at IS NULL OR due_at >= created_at),
  INDEX ix_request_status_due (status_code, due_at),
  INDEX ix_request_client_date (client_id, created_at),
  INDEX ix_request_fault_date (fault_type_id, created_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS request_assignment (
  assignment_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id BIGINT UNSIGNED NOT NULL,
  specialist_id BIGINT UNSIGNED NOT NULL,
  assignment_kind ENUM('primary','helper') NOT NULL,
  assigned_by BIGINT UNSIGNED NOT NULL,
  assigned_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  -- MySQL допускает несколько NULL в UNIQUE, но только одного основного исполнителя на заявку.
  primary_request_id BIGINT UNSIGNED GENERATED ALWAYS AS
    (CASE WHEN assignment_kind = 'primary' THEN request_id ELSE NULL END) STORED,
  CONSTRAINT fk_assignment_request FOREIGN KEY (request_id) REFERENCES repair_request(request_id),
  CONSTRAINT fk_assignment_specialist FOREIGN KEY (specialist_id) REFERENCES app_user(user_id),
  CONSTRAINT fk_assignment_author FOREIGN KEY (assigned_by) REFERENCES app_user(user_id),
  CONSTRAINT uq_assignment_member UNIQUE (request_id, specialist_id),
  CONSTRAINT uq_assignment_primary UNIQUE (primary_request_id),
  INDEX ix_assignment_specialist (specialist_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS request_comment (
  comment_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id BIGINT UNSIGNED NOT NULL,
  author_id BIGINT UNSIGNED NOT NULL,
  comment_text TEXT NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_comment_request FOREIGN KEY (request_id) REFERENCES repair_request(request_id),
  CONSTRAINT fk_comment_author FOREIGN KEY (author_id) REFERENCES app_user(user_id),
  CONSTRAINT chk_comment_text CHECK (CHAR_LENGTH(TRIM(comment_text)) > 0),
  INDEX ix_comment_request_date (request_id, created_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS status_history (
  history_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id BIGINT UNSIGNED NOT NULL,
  old_status ENUM('pending','in_progress','done') NULL,
  new_status ENUM('pending','in_progress','done') NOT NULL,
  changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_history_request FOREIGN KEY (request_id) REFERENCES repair_request(request_id),
  INDEX ix_history_request_date (request_id, changed_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS notification (
  notification_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id BIGINT UNSIGNED NOT NULL,
  recipient_user_id BIGINT UNSIGNED NULL,
  recipient_client_id BIGINT UNSIGNED NULL,
  event_code ENUM('assigned','status_changed','completed','deadline_extended') NOT NULL,
  message_text VARCHAR(500) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  read_at DATETIME NULL,
  CONSTRAINT fk_notification_request FOREIGN KEY (request_id) REFERENCES repair_request(request_id),
  CONSTRAINT fk_notification_user FOREIGN KEY (recipient_user_id) REFERENCES app_user(user_id),
  CONSTRAINT fk_notification_client FOREIGN KEY (recipient_client_id) REFERENCES client(client_id),
  CONSTRAINT chk_notification_recipient CHECK
    ((recipient_user_id IS NULL) <> (recipient_client_id IS NULL)),
  INDEX ix_notification_user_unread (recipient_user_id, read_at),
  INDEX ix_notification_client_unread (recipient_client_id, read_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS deadline_extension (
  extension_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id BIGINT UNSIGNED NOT NULL,
  manager_id BIGINT UNSIGNED NOT NULL,
  old_due_at DATETIME NOT NULL,
  new_due_at DATETIME NOT NULL,
  reason_text VARCHAR(500) NOT NULL,
  client_approved_at DATETIME NOT NULL,
  agreement_reference VARCHAR(255) NOT NULL,
  recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_extension_request FOREIGN KEY (request_id) REFERENCES repair_request(request_id),
  CONSTRAINT fk_extension_manager FOREIGN KEY (manager_id) REFERENCES app_user(user_id),
  CONSTRAINT chk_extension_order CHECK (new_due_at > old_due_at),
  INDEX ix_extension_request (request_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS repair_work (
  work_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id BIGINT UNSIGNED NOT NULL,
  specialist_id BIGINT UNSIGNED NOT NULL,
  work_description TEXT NOT NULL,
  failure_cause VARCHAR(500) NULL,
  minutes_spent INT UNSIGNED NOT NULL,
  labor_cost DECIMAL(12,2) NOT NULL DEFAULT 0,
  performed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_work_request FOREIGN KEY (request_id) REFERENCES repair_request(request_id),
  CONSTRAINT fk_work_specialist FOREIGN KEY (specialist_id) REFERENCES app_user(user_id),
  CONSTRAINT chk_work_minutes CHECK (minutes_spent > 0),
  CONSTRAINT chk_work_cost CHECK (labor_cost >= 0),
  INDEX ix_work_request (request_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS part_usage (
  usage_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  work_id BIGINT UNSIGNED NOT NULL,
  part_name VARCHAR(150) NOT NULL,
  quantity DECIMAL(10,2) NOT NULL,
  unit_cost DECIMAL(12,2) NOT NULL,
  CONSTRAINT fk_part_work FOREIGN KEY (work_id) REFERENCES repair_work(work_id),
  CONSTRAINT chk_part_quantity CHECK (quantity > 0),
  CONSTRAINT chk_part_cost CHECK (unit_cost >= 0),
  INDEX ix_part_work (work_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS service_feedback (
  feedback_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id BIGINT UNSIGNED NOT NULL UNIQUE,
  client_id BIGINT UNSIGNED NOT NULL,
  rating TINYINT UNSIGNED NOT NULL,
  comment_text VARCHAR(1000) NULL,
  external_form_response_id VARCHAR(255) NULL UNIQUE,
  submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_feedback_request FOREIGN KEY (request_id) REFERENCES repair_request(request_id),
  CONSTRAINT fk_feedback_client FOREIGN KEY (client_id) REFERENCES client(client_id),
  CONSTRAINT chk_feedback_rating CHECK (rating BETWEEN 1 AND 5)
) ENGINE=InnoDB;

CREATE OR REPLACE VIEW v_request_register AS
SELECT r.request_id, r.request_number, r.created_at, r.status_code, r.priority,
       r.due_at, r.completed_at, c.full_name AS client_name,
       e.equipment_type, e.model, e.serial_number, f.name AS fault_type,
       r.problem_description, u.full_name AS primary_specialist
FROM repair_request r
JOIN client c ON c.client_id = r.client_id
JOIN equipment e ON e.equipment_id = r.equipment_id
JOIN fault_type f ON f.fault_type_id = r.fault_type_id
LEFT JOIN request_assignment a ON a.request_id = r.request_id AND a.assignment_kind = 'primary'
LEFT JOIN app_user u ON u.user_id = a.specialist_id;

CREATE OR REPLACE VIEW v_active_queue AS
SELECT v.*, CASE WHEN v.due_at < NOW() THEN 1 ELSE 0 END AS is_overdue
FROM v_request_register v
WHERE v.status_code <> 'done';

CREATE OR REPLACE VIEW v_service_statistics AS
SELECT COUNT(*) AS total_requests,
       SUM(status_code = 'done') AS completed_requests,
       ROUND(AVG(CASE WHEN status_code = 'done'
         THEN TIMESTAMPDIFF(MINUTE, created_at, completed_at) / 60 END), 2)
         AS avg_completion_hours
FROM repair_request;

CREATE OR REPLACE VIEW v_fault_statistics AS
SELECT f.fault_type_id, f.name AS fault_type,
       COUNT(r.request_id) AS request_count,
       COALESCE(SUM(r.status_code = 'done'), 0) AS completed_count
FROM fault_type f LEFT JOIN repair_request r ON r.fault_type_id = f.fault_type_id
GROUP BY f.fault_type_id, f.name;

DROP PROCEDURE IF EXISTS sp_create_request;
DROP PROCEDURE IF EXISTS sp_assign_specialist;
DROP PROCEDURE IF EXISTS sp_change_status;
DROP PROCEDURE IF EXISTS sp_extend_deadline;
DROP TRIGGER IF EXISTS trg_request_bi;
DROP TRIGGER IF EXISTS trg_request_bu;
DROP TRIGGER IF EXISTS trg_request_ai;
DROP TRIGGER IF EXISTS trg_request_au;
DROP TRIGGER IF EXISTS trg_assignment_bi;
DROP TRIGGER IF EXISTS trg_assignment_ai;

DELIMITER $$
CREATE TRIGGER trg_request_bi BEFORE INSERT ON repair_request FOR EACH ROW
BEGIN
  IF NOT EXISTS (SELECT 1 FROM equipment
                 WHERE equipment_id = NEW.equipment_id AND client_id = NEW.client_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Оборудование не принадлежит клиенту заявки';
  END IF;
  IF NEW.status_code = 'done' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Новая заявка не может быть выполненной';
  END IF;
END$$

CREATE TRIGGER trg_request_bu BEFORE UPDATE ON repair_request FOR EACH ROW
BEGIN
  IF NOT EXISTS (SELECT 1 FROM equipment
                 WHERE equipment_id = NEW.equipment_id AND client_id = NEW.client_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Оборудование не принадлежит клиенту заявки';
  END IF;
  IF NEW.status_code = 'done' AND OLD.status_code <> 'done' THEN
    SET NEW.completed_at = CURRENT_TIMESTAMP;
  ELSEIF NEW.status_code <> 'done' THEN
    SET NEW.completed_at = NULL;
  END IF;
END$$

CREATE TRIGGER trg_request_ai AFTER INSERT ON repair_request FOR EACH ROW
BEGIN
  INSERT INTO status_history(request_id, old_status, new_status)
  VALUES (NEW.request_id, NULL, NEW.status_code);
END$$

CREATE TRIGGER trg_request_au AFTER UPDATE ON repair_request FOR EACH ROW
BEGIN
  IF OLD.status_code <> NEW.status_code THEN
    INSERT INTO status_history(request_id, old_status, new_status)
    VALUES (NEW.request_id, OLD.status_code, NEW.status_code);
    INSERT INTO notification(request_id, recipient_client_id, event_code, message_text)
    VALUES (NEW.request_id, NEW.client_id,
            IF(NEW.status_code = 'done', 'completed', 'status_changed'),
            CONCAT('Заявка ', NEW.request_number, ': статус ', NEW.status_code));
    INSERT INTO notification(request_id, recipient_user_id, event_code, message_text)
    SELECT NEW.request_id, a.specialist_id,
           IF(NEW.status_code = 'done', 'completed', 'status_changed'),
           CONCAT('Заявка ', NEW.request_number, ': статус ', NEW.status_code)
    FROM request_assignment a WHERE a.request_id = NEW.request_id;
  END IF;
END$$

CREATE TRIGGER trg_assignment_bi BEFORE INSERT ON request_assignment FOR EACH ROW
BEGIN
  IF NOT EXISTS (SELECT 1 FROM app_user WHERE user_id = NEW.specialist_id
                 AND role_code = 'specialist' AND is_active = TRUE) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Назначаемый пользователь должен быть активным специалистом';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM app_user WHERE user_id = NEW.assigned_by
                 AND role_code IN ('manager','admin') AND is_active = TRUE) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Назначать исполнителя может менеджер или администратор';
  END IF;
END$$

CREATE TRIGGER trg_assignment_ai AFTER INSERT ON request_assignment FOR EACH ROW
BEGIN
  INSERT INTO notification(request_id, recipient_user_id, event_code, message_text)
  SELECT NEW.request_id, NEW.specialist_id, 'assigned',
         CONCAT('Вы назначены на заявку ', r.request_number)
  FROM repair_request r WHERE r.request_id = NEW.request_id;
END$$

CREATE PROCEDURE sp_create_request(
  IN p_request_number VARCHAR(30), IN p_client_id BIGINT UNSIGNED,
  IN p_equipment_id BIGINT UNSIGNED, IN p_fault_type_id SMALLINT UNSIGNED,
  IN p_problem_description TEXT, IN p_priority VARCHAR(12), IN p_due_at DATETIME)
BEGIN
  IF p_priority NOT IN ('low','normal','high','critical') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Недопустимый приоритет';
  END IF;
  INSERT INTO repair_request(request_number, client_id, equipment_id, fault_type_id,
                             problem_description, priority, due_at)
  VALUES(p_request_number, p_client_id, p_equipment_id, p_fault_type_id,
         p_problem_description, p_priority, p_due_at);
  SELECT LAST_INSERT_ID() AS request_id;
END$$

CREATE PROCEDURE sp_assign_specialist(
  IN p_request_id BIGINT UNSIGNED, IN p_specialist_id BIGINT UNSIGNED,
  IN p_manager_id BIGINT UNSIGNED, IN p_kind VARCHAR(10))
BEGIN
  IF p_kind NOT IN ('primary','helper') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Недопустимый тип назначения';
  END IF;
  INSERT INTO request_assignment(request_id, specialist_id, assigned_by, assignment_kind)
  VALUES(p_request_id, p_specialist_id, p_manager_id, p_kind);
END$$

CREATE PROCEDURE sp_change_status(
  IN p_request_id BIGINT UNSIGNED, IN p_status VARCHAR(20))
BEGIN
  IF p_status NOT IN ('pending','in_progress','done') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Недопустимый статус';
  END IF;
  IF p_status = 'done' AND NOT EXISTS
    (SELECT 1 FROM repair_work WHERE request_id = p_request_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Для завершения заявки требуется запись о работе';
  END IF;
  UPDATE repair_request SET status_code = p_status WHERE request_id = p_request_id;
  IF ROW_COUNT() = 0 AND NOT EXISTS
    (SELECT 1 FROM repair_request WHERE request_id = p_request_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Заявка не найдена';
  END IF;
END$$

CREATE PROCEDURE sp_extend_deadline(
  IN p_request_id BIGINT UNSIGNED, IN p_manager_id BIGINT UNSIGNED,
  IN p_new_due_at DATETIME, IN p_reason VARCHAR(500),
  IN p_client_approved_at DATETIME, IN p_agreement_reference VARCHAR(255))
BEGIN
  DECLARE v_old_due_at DATETIME;
  DECLARE v_number VARCHAR(30);
  DECLARE v_client_id BIGINT UNSIGNED;
  IF NOT EXISTS (SELECT 1 FROM app_user WHERE user_id = p_manager_id
                 AND role_code = 'manager' AND is_active = TRUE) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Срок продлевает только активный менеджер';
  END IF;
  IF p_client_approved_at IS NULL OR p_agreement_reference IS NULL
     OR CHAR_LENGTH(TRIM(p_agreement_reference)) = 0
     OR p_reason IS NULL OR CHAR_LENGTH(TRIM(p_reason)) = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Нужны причина и подтверждение согласия клиента';
  END IF;
  START TRANSACTION;
  SELECT due_at, request_number, client_id
    INTO v_old_due_at, v_number, v_client_id
  FROM repair_request WHERE request_id = p_request_id AND status_code <> 'done' FOR UPDATE;
  IF v_old_due_at IS NULL OR p_new_due_at <= v_old_due_at THEN
    ROLLBACK;
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Новый срок должен быть позже текущего';
  END IF;
  INSERT INTO deadline_extension(request_id, manager_id, old_due_at, new_due_at,
                                 reason_text, client_approved_at, agreement_reference)
  VALUES(p_request_id, p_manager_id, v_old_due_at, p_new_due_at,
         p_reason, p_client_approved_at, p_agreement_reference);
  UPDATE repair_request SET due_at = p_new_due_at WHERE request_id = p_request_id;
  INSERT INTO notification(request_id, recipient_client_id, event_code, message_text)
  VALUES(p_request_id, v_client_id, 'deadline_extended',
         CONCAT('Срок заявки ', v_number, ' продлен до ', p_new_due_at));
  COMMIT;
END$$
DELIMITER ;

-- События notification сохраняются в БД. Доставка по почте и QR-код Google Forms
-- требуют приложения, адреса формы и отдельной настройки; в задачи дней 1–2 не входят.

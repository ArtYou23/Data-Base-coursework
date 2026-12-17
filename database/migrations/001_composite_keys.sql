BEGIN;

ALTER TABLE room_equipment
    DROP CONSTRAINT room_equipment_pkey,
    DROP CONSTRAINT room_equipment_room_id_equipment_id_key,
    DROP COLUMN id,
    ADD PRIMARY KEY (room_id, equipment_id);

ALTER TABLE booking_services
    DROP CONSTRAINT booking_services_pkey,
    DROP CONSTRAINT booking_services_booking_id_service_id_key,
    DROP COLUMN id,
    ADD PRIMARY KEY (booking_id, service_id);

COMMIT;
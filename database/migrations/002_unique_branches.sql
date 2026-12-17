ALTER TABLE branches
ADD CONSTRAINT branches_name_address_unique
UNIQUE (name, address);
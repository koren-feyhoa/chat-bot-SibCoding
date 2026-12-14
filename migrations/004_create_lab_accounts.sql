CREATE TABLE accounts (
    id bigint PRIMARY KEY,
    balance numeric(12,2) NOT NULL,
    CONSTRAINT accounts_nonnegative_balance CHECK (balance >= 0)
);

INSERT INTO accounts(id, balance) VALUES (1, 1000.00), (2, 500.00);

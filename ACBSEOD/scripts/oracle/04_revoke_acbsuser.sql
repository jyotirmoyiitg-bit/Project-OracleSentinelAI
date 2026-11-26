-- ACBS Sentinel: lock ACBSUSER and revoke its access. No data is deleted.
-- Run as SYSDBA (or a DBA with GRANT ANY OBJECT PRIVILEGE) in the ACBS PDB.
SET SERVEROUTPUT ON
WHENEVER OSERROR EXIT FAILURE
WHENEVER SQLERROR EXIT SQL.SQLCODE

DECLARE
    user_count PLS_INTEGER;
BEGIN
    IF SYS_CONTEXT('USERENV', 'CON_NAME') IN ('CDB$ROOT', 'PDB$SEED') THEN
        RAISE_APPLICATION_ERROR(-20001, 'Connect to the ACBS PDB before revoking access.');
    END IF;
    SELECT COUNT(*) INTO user_count FROM SYS.DBA_USERS WHERE username = 'ACBSUSER';
    IF user_count = 0 THEN
        RAISE_APPLICATION_ERROR(-20002, 'ACBSUSER does not exist in this container.');
    END IF;
END;
/

-- Lock first, so new sessions stop even if a revoke below fails.
ALTER USER ACBSUSER ACCOUNT LOCK;

DECLARE
    revoked PLS_INTEGER := 0;
BEGIN
    FOR grant_row IN (
        SELECT owner, table_name, privilege
        FROM SYS.DBA_TAB_PRIVS
        WHERE grantee = 'ACBSUSER' AND owner IN ('BSDTADLS', 'LX_DTA')
    ) LOOP
        EXECUTE IMMEDIATE 'REVOKE ' || grant_row.privilege || ' ON "' || grant_row.owner || '"."' || grant_row.table_name || '" FROM ACBSUSER';
        revoked := revoked + 1;
    END LOOP;
    DBMS_OUTPUT.PUT_LINE(revoked || ' object grants revoked.');
END;
/

REVOKE CREATE SESSION FROM ACBSUSER;

-- To remove the account completely afterwards:
--   DROP USER ACBSUSER;

SELECT username, account_status FROM SYS.DBA_USERS WHERE username = 'ACBSUSER';

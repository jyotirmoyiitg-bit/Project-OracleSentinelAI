-- ACBS Sentinel: read-only access for ACBSUSER to the BSDTADLS and LX_DTA schemas. Rerunnable.
-- Run as SYSDBA (or a DBA with GRANT ANY OBJECT PRIVILEGE) in the ACBS PDB, after ACBSUSER exists.
--
-- READ is granted, not SELECT: READ cannot lock rows (no SELECT ... FOR UPDATE, no LOCK TABLE).
-- Nothing is granted that inserts, updates, deletes, or changes any object.
-- Oracle 19c has no schema-wide grant, so each table and view is granted. Run this again after
-- new tables or views are added to either schema.
-- (On Oracle 23ai the two loops can be replaced by:
--    GRANT READ ANY TABLE ON SCHEMA BSDTADLS TO ACBSUSER;
--    GRANT READ ANY TABLE ON SCHEMA LX_DTA TO ACBSUSER;)
SET SERVEROUTPUT ON
WHENEVER OSERROR EXIT FAILURE
WHENEVER SQLERROR EXIT SQL.SQLCODE

DECLARE
    user_count PLS_INTEGER;
    schema_count PLS_INTEGER;
BEGIN
    IF SYS_CONTEXT('USERENV', 'CON_NAME') IN ('CDB$ROOT', 'PDB$SEED') THEN
        RAISE_APPLICATION_ERROR(-20001, 'Connect to the ACBS PDB before granting access.');
    END IF;
    SELECT COUNT(*) INTO user_count FROM SYS.DBA_USERS WHERE username = 'ACBSUSER';
    IF user_count = 0 THEN
        RAISE_APPLICATION_ERROR(-20002, 'ACBSUSER does not exist in this container. Run 01_create_acbsuser.sql first.');
    END IF;
    SELECT COUNT(*) INTO schema_count FROM SYS.DBA_USERS WHERE username IN ('BSDTADLS', 'LX_DTA');
    IF schema_count < 2 THEN
        RAISE_APPLICATION_ERROR(-20003, 'BSDTADLS and LX_DTA must both exist in this container.');
    END IF;
END;
/

GRANT CREATE SESSION TO ACBSUSER;

DECLARE
    granted PLS_INTEGER := 0;
    failed PLS_INTEGER := 0;
BEGIN
    FOR obj IN (
        SELECT owner, object_name, object_type
        FROM SYS.DBA_OBJECTS
        WHERE owner IN ('BSDTADLS', 'LX_DTA')
          AND object_type IN ('TABLE', 'VIEW')
          AND generated = 'N'
          AND object_name NOT LIKE 'BIN$%'
        ORDER BY owner, object_name
    ) LOOP
        BEGIN
            EXECUTE IMMEDIATE 'GRANT READ ON "' || obj.owner || '"."' || obj.object_name || '" TO ACBSUSER';
            granted := granted + 1;
        EXCEPTION
            WHEN OTHERS THEN
                -- For example ORA-01720 on a view over another schema's table that BSDTADLS may not re-grant.
                failed := failed + 1;
                DBMS_OUTPUT.PUT_LINE('Not granted: ' || obj.owner || '.' || obj.object_name || ' (' || obj.object_type || '): ' || SQLERRM);
        END;
    END LOOP;
    DBMS_OUTPUT.PUT_LINE('READ granted on ' || granted || ' tables and views; ' || failed || ' not granted.');
END;
/

-- The batch table List Batch and List Run Date read. Fails the script if it is missing.
GRANT READ ON BSDTADLS.J_SYRB TO ACBSUSER;

SELECT owner, privilege, COUNT(*) AS objects
FROM SYS.DBA_TAB_PRIVS
WHERE grantee = 'ACBSUSER'
GROUP BY owner, privilege
ORDER BY owner, privilege;

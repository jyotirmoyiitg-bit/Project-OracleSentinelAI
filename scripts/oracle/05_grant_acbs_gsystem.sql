-- Oracle Sentinel AI, Phase 31: read-only access for GSYSTEM to the five ACBS tables the ACBS EOD tab reads.
-- Run as SYSDBA (or a DBA with GRANT ANY OBJECT PRIVILEGE) only in a PDB that hosts ACBS, after GSYSTEM exists
-- and 02_grant_readonly_monitoring.sql has run. Rerunnable.
--
-- READ is granted, not SELECT: READ cannot lock rows (no SELECT ... FOR UPDATE, no LOCK TABLE).
-- Nothing else in BSDTADLS is granted, and nothing that inserts, updates, deletes, or changes an object.
--   J_SYSPF  ACBS version (detection)
--   J_SYRB   batch runs (Query01, Query02, Query03)
--   J_SYRL   run steps (Query03)
--   J_SYRS   step definitions (Query03)
--   J_CTDE   status descriptions, code table T0590 (Query03)
SET SERVEROUTPUT ON
WHENEVER OSERROR EXIT FAILURE
WHENEVER SQLERROR EXIT SQL.SQLCODE

DECLARE
    user_count PLS_INTEGER;
    table_count PLS_INTEGER;
BEGIN
    IF SYS_CONTEXT('USERENV', 'CON_NAME') IN ('CDB$ROOT', 'PDB$SEED') THEN
        RAISE_APPLICATION_ERROR(-20001, 'Connect to the ACBS PDB before granting access.');
    END IF;
    SELECT COUNT(*) INTO user_count FROM SYS.DBA_USERS WHERE username = 'GSYSTEM';
    IF user_count = 0 THEN
        RAISE_APPLICATION_ERROR(-20002, 'GSYSTEM does not exist in this container. Run 01_create_gsystem.sql first.');
    END IF;
    SELECT COUNT(*) INTO user_count FROM SYS.DBA_USERS WHERE username = 'BSDTADLS';
    IF user_count = 0 THEN
        RAISE_APPLICATION_ERROR(-20003, 'This container has no BSDTADLS schema, so it does not host ACBS. Nothing was granted.');
    END IF;
    SELECT COUNT(*) INTO table_count FROM SYS.DBA_TABLES
    WHERE owner = 'BSDTADLS' AND table_name IN ('J_SYSPF', 'J_SYRB', 'J_SYRL', 'J_SYRS', 'J_CTDE');
    IF table_count < 5 THEN
        RAISE_APPLICATION_ERROR(-20004, 'BSDTADLS is missing one of J_SYSPF, J_SYRB, J_SYRL, J_SYRS, J_CTDE. Nothing was granted.');
    END IF;
END;
/

GRANT READ ON BSDTADLS.J_SYSPF TO GSYSTEM;
GRANT READ ON BSDTADLS.J_SYRB TO GSYSTEM;
GRANT READ ON BSDTADLS.J_SYRL TO GSYSTEM;
GRANT READ ON BSDTADLS.J_SYRS TO GSYSTEM;
GRANT READ ON BSDTADLS.J_CTDE TO GSYSTEM;

-- What GSYSTEM holds on BSDTADLS now. Only READ on the five tables is expected.
SELECT table_name, privilege
FROM SYS.DBA_TAB_PRIVS
WHERE grantee = 'GSYSTEM' AND owner = 'BSDTADLS'
ORDER BY table_name, privilege;

PROMPT ACBS EOD grants applied: READ on BSDTADLS.J_SYSPF, J_SYRB, J_SYRL, J_SYRS and J_CTDE.
PROMPT In Oracle Sentinel, open the database, then ACBS EOD, and choose Check again.

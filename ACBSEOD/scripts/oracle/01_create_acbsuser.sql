-- ACBS Sentinel: create the read-only ACBS account.
-- Run in SQL*Plus/SQLcl as SYSDBA (or a DBA with GRANT ANY OBJECT PRIVILEGE) connected to the ACBS PDB.
-- For an existing ACBSUSER account, run 02_grant_acbsuser_readonly.sql instead.
SET ECHO OFF
SET VERIFY OFF
SET DEFINE ON
SET SERVEROUTPUT ON
WHENEVER OSERROR EXIT FAILURE
WHENEVER SQLERROR EXIT SQL.SQLCODE

BEGIN
    IF SYS_CONTEXT('USERENV', 'CON_NAME') IN ('CDB$ROOT', 'PDB$SEED') THEN
        RAISE_APPLICATION_ERROR(-20001, 'Connect to the ACBS PDB, not CDB$ROOT/PDB$SEED.');
    END IF;
END;
/

-- Use a unique password without double quotes or ampersands (SQL*Plus substitution).
-- Do not spool this session or supply the password on the command line.
ACCEPT acbsuser_password CHAR PROMPT 'New ACBSUSER password: ' HIDE
CREATE USER ACBSUSER IDENTIFIED BY "&acbsuser_password";
UNDEFINE acbsuser_password

-- No tablespace quota and no CREATE privileges: the account only reads.
@@02_grant_acbsuser_readonly.sql

SELECT username, account_status FROM SYS.DBA_USERS WHERE username = 'ACBSUSER';
PROMPT ACBSUSER created. Connect as ACBSUSER to the same service and run 03_verify_acbsuser.sql.

-- Oracle Sentinel AI, Phase 31: remove GSYSTEM's access to BSDTADLS. The ACBS EOD tab then says which grant is missing.
-- Run as SYSDBA in the ACBS PDB. Rerunnable. Other monitoring grants are not changed.
SET SERVEROUTPUT ON
WHENEVER OSERROR EXIT FAILURE
WHENEVER SQLERROR EXIT SQL.SQLCODE

DECLARE
    revoked PLS_INTEGER := 0;
BEGIN
    IF SYS_CONTEXT('USERENV', 'CON_NAME') IN ('CDB$ROOT', 'PDB$SEED') THEN
        RAISE_APPLICATION_ERROR(-20001, 'Connect to the ACBS PDB before revoking access.');
    END IF;
    -- Every object privilege GSYSTEM holds on BSDTADLS, including any granted outside 05_grant_acbs_gsystem.sql.
    FOR grant_row IN (
        SELECT table_name, privilege FROM SYS.DBA_TAB_PRIVS
        WHERE grantee = 'GSYSTEM' AND owner = 'BSDTADLS'
    ) LOOP
        EXECUTE IMMEDIATE 'REVOKE ' || grant_row.privilege || ' ON "BSDTADLS"."' || grant_row.table_name || '" FROM GSYSTEM';
        revoked := revoked + 1;
    END LOOP;
    DBMS_OUTPUT.PUT_LINE(revoked || ' BSDTADLS privileges revoked from GSYSTEM.');
END;
/

PROMPT GSYSTEM has no BSDTADLS grants now. Existing sessions are not terminated.

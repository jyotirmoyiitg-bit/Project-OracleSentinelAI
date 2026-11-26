-- ACBS Sentinel: check the ACBSUSER account. Connect as ACBSUSER to the ACBS service and run this.
-- It reads only counts and privileges, plus the number of batch names (Query01 counted).
SET PAGESIZE 100
SET LINESIZE 160
WHENEVER OSERROR EXIT FAILURE

PROMPT Session
SELECT SYS_CONTEXT('USERENV', 'SESSION_USER') AS session_user,
       SYS_CONTEXT('USERENV', 'CON_NAME') AS container
FROM dual;

PROMPT Tables visible in each schema
SELECT owner, COUNT(*) AS tables_visible
FROM all_tables
WHERE owner IN ('BSDTADLS', 'LX_DTA')
GROUP BY owner
ORDER BY owner;

PROMPT Object grants on the two schemas (expect READ, or SELECT, only)
SELECT owner, privilege, COUNT(*) AS objects
FROM user_tab_privs
WHERE grantee = SYS_CONTEXT('USERENV', 'SESSION_USER') AND owner IN ('BSDTADLS', 'LX_DTA')
GROUP BY owner, privilege
ORDER BY owner, privilege;

PROMPT System privileges (expect CREATE SESSION only)
SELECT privilege FROM session_privs ORDER BY privilege;

PROMPT Grants beyond reading (expect 0) - the same check ACBS Sentinel makes
SELECT COUNT(*) AS write_grants FROM (
  SELECT privilege FROM user_tab_privs
  WHERE grantee = SYS_CONTEXT('USERENV', 'SESSION_USER')
    AND owner IN ('BSDTADLS', 'LX_DTA') AND privilege NOT IN ('SELECT', 'READ')
  UNION ALL
  SELECT privilege FROM role_tab_privs
  WHERE owner IN ('BSDTADLS', 'LX_DTA') AND privilege NOT IN ('SELECT', 'READ')
  UNION ALL
  SELECT privilege FROM session_privs
  WHERE privilege LIKE '% ANY %'
    AND privilege NOT IN ('SELECT ANY TABLE', 'READ ANY TABLE', 'SELECT ANY DICTIONARY', 'SELECT ANY SEQUENCE')
);

PROMPT Batch table (Query01 counted)
SELECT COUNT(DISTINCT J_RRGI) AS batch_names FROM bsdtadls.J_SYRB;

PROMPT A read-only transaction must refuse a change (expect ORA-01456 or ORA-01031)
SET TRANSACTION READ ONLY;
WHENEVER SQLERROR CONTINUE
DELETE FROM bsdtadls.J_SYRB WHERE 1 = 0;
ROLLBACK;
PROMPT Done.

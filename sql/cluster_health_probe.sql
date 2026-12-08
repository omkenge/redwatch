-- RedWatch Cluster Health Probe SQL
-- Lightweight read-only query verifying Redshift Data API responsiveness and active sessions.
SELECT
    CURRENT_DATABASE() AS database_name,
    COUNT(*) AS active_sessions
FROM sys_session_history
WHERE LOWER(status) = 'active';

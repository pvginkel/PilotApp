-- The Users go from today's app to Core, whole and by their ids, Pilot's own among them.
-- What today's app keeps for itself, `join_calls` and `alarm_seen_at`, is in `moved` and
-- goes nowhere.
--
-- It can be run again, as long as neither app has a pod. So it also puts Core's Users back
-- from today's app, where Core's database was lost, made anew or set back.

LOCK TABLE users, app_events;

-- It loses nobody. Pilot's own User is another one in a new database of Core's, and gives
-- way to the one that today's record points at.
DO $$
DECLARE
    lost text;
BEGIN
    SELECT string_agg(format('%s (%s)', handle, kind_code), ', ' ORDER BY handle)
    INTO lost
    FROM users
    WHERE kind_code <> 'agent'
        AND NOT EXISTS (SELECT FROM moved WHERE (data ->> 'id')::uuid = users.id);
    IF lost IS NOT NULL THEN
        RAISE EXCEPTION 'Core has somebody whom today''s app has not by their id, and who'
            ' would be lost: %', lost;
    END IF;
    IF NOT EXISTS (SELECT FROM moved WHERE data ->> 'kind_code' = 'agent') THEN
        RAISE EXCEPTION 'today''s app has no User for Pilot, and Core would have none';
    END IF;
END $$;

-- An event may tell of nobody whom the table hasn't. The numbers go on from the last one.
DELETE FROM app_events;
DELETE FROM users;

INSERT INTO users (
    id, kind_code, subject, handle, name, email, alarms, avatar_slot, created_at,
    last_seen_at
)
SELECT
    given.id, given.kind_code, given.subject, given.handle, given.name, given.email,
    given.alarms, given.avatar_slot, given.created_at, given.last_seen_at
FROM moved, jsonb_populate_record(NULL::users, data) AS given;

-- What Core has now, read back beside what today's app has. A User is the same where every
-- column of Core's has the value that today's app has under its name.
CREATE TEMPORARY TABLE compared ON COMMIT DROP AS
SELECT
    coalesce(data ->> 'kind_code', kind_code::text) AS kind,
    data IS NOT NULL AS at_todays,
    users.id IS NOT NULL AS at_cores,
    coalesce(data ->> 'handle', handle) AS handle,
    avatar_slot,
    alarms,
    coalesce(('{"last_seen_at": null}' || data) @> to_jsonb(users), false) AS same
FROM moved
FULL JOIN users ON users.id = (data ->> 'id')::uuid;

DO $$
DECLARE
    other text;
BEGIN
    SELECT string_agg(handle, ', ' ORDER BY handle) INTO other
    FROM compared WHERE NOT same;
    IF other IS NOT NULL THEN
        RAISE EXCEPTION 'Core would have other values than today''s app of %', other;
    END IF;
END $$;

SELECT
    coalesce(kind, 'all') AS "kind",
    count(*) FILTER (WHERE at_todays) AS "Users in today's app",
    count(*) FILTER (WHERE at_cores) AS "Users at Core"
FROM compared
GROUP BY ROLLUP (compared.kind)
ORDER BY grouping(compared.kind), compared.kind;

SELECT
    handle AS "handle",
    kind AS "kind",
    avatar_slot AS "place in the colours",
    CASE WHEN alarms THEN 'on' ELSE 'off' END AS "alarms",
    CASE WHEN same THEN 'yes' ELSE 'no' END AS "the same in every value"
FROM compared
ORDER BY kind, handle;

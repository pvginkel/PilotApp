-- Every User of today's app, by the names of the columns that its table has: with
-- `last_seen_at` before its revision 0079 and without it from then on.
SELECT to_jsonb(users) FROM users

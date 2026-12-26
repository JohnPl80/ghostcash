-- 0008_topic_remakes.sql
-- Controlled remakes of proven winners (CLAUDE.md section 15: "allow
-- controlled variations of proven winners"). A topic row with remake_of
-- set is a deliberate new version of that content item's idea, written
-- fresh; topic selection lets it past the repeat and rotation checks.
-- Owner's decision 2026-12-26, after the third, fully rewritten Scorpio
-- eagle video became Aetherians' most-viewed video (1,514 views).
ALTER TABLE topics ADD COLUMN remake_of INTEGER REFERENCES content(id) ON DELETE SET NULL;

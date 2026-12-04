-- Local roles match production: neither is a superuser, and neither bypasses RLS.
-- The postgres login exists only to bootstrap the cluster.

create role boagent_owner nosuperuser nobypassrls login password 'boagent_owner';
create role boagent_app nosuperuser nobypassrls login password 'boagent_app';

grant connect on database boagent to boagent_owner;
grant connect on database boagent to boagent_app;
grant create on database boagent to boagent_owner;
grant usage, create on schema public to boagent_owner;
grant usage on schema public to boagent_app;

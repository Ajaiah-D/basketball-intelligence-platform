-- Every contract on each team's books, one row per player per season he is
-- owed for, from the newest look at Basketball-Reference's contracts pages.
-- Unlike mart_team_contracts (what a team paid in a past season), this is
-- the money still ahead, as it stands today.
--
-- raw.team_future_contracts only exists once ingestion/team_contracts_ingest.py
-- has succeeded once. The refresh treats that step as non-fatal, so without
-- the table this builds empty, with the same columns, instead of failing the
-- whole build.
{%- set contracts = source('raw', 'team_future_contracts') %}

{% if execute and load_relation(contracts) is none -%}

select
    cast(null as varchar)   as snapshot_season,
    cast(null as varchar)   as team_abbreviation,
    cast(null as varchar)   as bbref_player_id,
    cast(null as varchar)   as player,
    cast(null as varchar)   as contract_season,
    cast(null as bigint)    as salary_usd,
    cast(null as varchar)   as option_type,
    cast(null as bigint)    as guaranteed_usd,
    cast(null as timestamp) as fetched_at_utc
where false

{%- else -%}

select
    cast(snapshot_season as varchar)   as snapshot_season,
    cast(team_abbreviation as varchar) as team_abbreviation,
    cast(bbref_player_id as varchar)   as bbref_player_id,
    cast(player as varchar)            as player,
    cast(contract_season as varchar)   as contract_season,
    cast(salary_usd as bigint)         as salary_usd,
    -- 'player' or 'team' when that season is an option, else null.
    cast(option_type as varchar)       as option_type,
    -- What is left of the player's whole deal that is guaranteed, the same
    -- on each of his rows: never sum it across seasons.
    cast(guaranteed_usd as bigint)     as guaranteed_usd,
    cast(fetched_at_utc as timestamp)  as fetched_at_utc
from {{ contracts }}
where snapshot_season = (select max(snapshot_season) from {{ contracts }})

{%- endif %}

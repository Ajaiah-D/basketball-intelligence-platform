-- One row per player per season, 2005-06 on: the NBA's base stats as season
-- totals (LeagueDashPlayerStats, Base measure), kept for fouls drawn (PFD),
-- which no other source has. One row per player, a traded player's teams
-- already added up. base_minutes is the same endpoint's minutes, the
-- denominator for fouls_drawn_per_36 in mart_player_scoring.
--
-- The API answers earlier seasons with a PFD column that is nearly all
-- zeros (2004-05: 96 fouls drawn against 55,671 committed), so a season
-- before 2005-06 is left out even if one was ingested.

select
    cast(season as varchar)              as season,
    cast("PLAYER_ID" as bigint)          as player_id,
    cast("GP" as integer)                as games_played,
    cast("MIN" as double)                as base_minutes,
    cast("PF" as double)                 as personal_fouls,
    cast("PFD" as double)                as fouls_drawn
from {{ source('raw', 'player_base') }}
where cast(left(cast(season as varchar), 4) as integer) >= 2005
qualify row_number() over (partition by season, "PLAYER_ID" order by "MIN" desc) = 1

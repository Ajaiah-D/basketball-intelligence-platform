-- A play type row's games must be the NBA's own GP for that team, side and
-- play type, not a game log count: per-game possessions divide by it. Returns
-- the mart rows with no raw row carrying the same GP.

select m.season, m.team_id, m.side, m.skill, m.games
from {{ ref('mart_team_style') }} m
where m.skill_group = 'play_type'
  and not exists (
      select 1
      from {{ source('raw', 'team_play_types') }} r
      where cast(r.season as varchar) = m.season
        and cast(r."TEAM_ID" as bigint) = m.team_id
        and cast(r."SIDE" as varchar) = m.side
        and lower(cast(r."PLAY_TYPE" as varchar)) = m.skill
        and cast(r."GP" as integer) = m.games
  )

-- The two scouting marts must have one row per key. A duplicate would
-- double a team's skill (or a player's) in the Scouting tab's percentiles
-- and labels, so fail loudly. Any row here is a failure.

select 'mart_team_style' as model, season,
       cast(team_id as varchar) || '/' || side || '/' || skill as entity,
       count(*) as rows
from {{ ref('mart_team_style') }}
group by season, team_id, side, skill
having count(*) > 1

union all

select 'mart_player_skill' as model, season,
       cast(player_id as varchar) || '/' || cast(team_id as varchar) || '/' || skill as entity,
       count(*) as rows
from {{ ref('mart_player_skill') }}
group by season, player_id, team_id, skill
having count(*) > 1

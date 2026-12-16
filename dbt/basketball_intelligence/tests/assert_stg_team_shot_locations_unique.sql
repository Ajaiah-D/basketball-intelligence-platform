-- One row per team, season and side.

select season, team_id, side, count(*) as n
from {{ ref('stg_team_shot_locations') }}
group by all
having count(*) > 1

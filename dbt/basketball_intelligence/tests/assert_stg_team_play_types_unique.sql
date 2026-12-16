-- One row per team, season, side and play type.

select season, team_id, side, play_type, count(*) as n
from {{ ref('stg_team_play_types') }}
group by all
having count(*) > 1

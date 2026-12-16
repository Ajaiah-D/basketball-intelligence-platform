-- Every scouting percentile is a real 0-100 grade when it is not null. An
-- out-of-range value means the ranking arithmetic broke (a one-team group,
-- a divide by zero, a wrong partition) and the Scouting tab's thresholds
-- would silently mean something else. Any row here is a failure.

select 'mart_team_style' as model, season, team_id, skill,
       'efficiency_pctile' as measure, efficiency_pctile as value
from {{ ref('mart_team_style') }}
where efficiency_pctile < 0 or efficiency_pctile > 100

union all

select 'mart_team_style', season, team_id, skill,
       'frequency_pctile', frequency_pctile
from {{ ref('mart_team_style') }}
where frequency_pctile < 0 or frequency_pctile > 100

union all

select 'mart_player_skill', season, team_id, skill,
       'efficiency_pctile', efficiency_pctile
from {{ ref('mart_player_skill') }}
where efficiency_pctile < 0 or efficiency_pctile > 100

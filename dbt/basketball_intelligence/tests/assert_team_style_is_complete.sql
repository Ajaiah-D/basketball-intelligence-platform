-- Every season in mart_team_style must have all 30 teams on all 17 skills
-- (9 play types, 5 zones, 3 factors) on both sides: 30 * 17 * 2 = 1020 rows.
-- A season short of that means a pull or a join dropped teams or skills and
-- the Scouting tab would rank a partial league. Any row here is a failure.

select season, count(*) as row_count
from {{ ref('mart_team_style') }}
group by season
having count(*) < 1020

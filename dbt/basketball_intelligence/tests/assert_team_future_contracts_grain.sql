-- One row per player per season on a team's books, never before the season
-- the snapshot was taken in.
select team_abbreviation, bbref_player_id, contract_season, count(*) as n
from {{ ref('mart_team_future_contracts') }}
group by 1, 2, 3
having count(*) > 1 or min(contract_season) < min(snapshot_season)

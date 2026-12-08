-- Fouls drawn (stg_player_base, mart_player_scoring.fouls_drawn_per_36):
-- never negative, there for every player with 100+ base minutes from
-- 2005-06 on, and never before 2005-06, where the API's PFD is nearly all
-- zeros. A null for a 100-minute player means the mart's join lost him.

select season, player_id, 'negative fouls drawn or minutes' as problem
from {{ ref('stg_player_base') }}
where fouls_drawn < 0 or base_minutes < 0 or personal_fouls < 0

union all

select season, player_id, 'negative fouls drawn per 36'
from {{ ref('mart_player_scoring') }}
where fouls_drawn_per_36 < 0

union all

select b.season, b.player_id, 'no fouls drawn per 36 for a 100-minute player'
from {{ ref('stg_player_base') }} b
left join {{ ref('mart_player_scoring') }} s
       on s.season = b.season and s.player_id = b.player_id
where b.base_minutes >= 100 and s.fouls_drawn_per_36 is null

union all

select season, player_id, 'fouls drawn before 2005-06'
from {{ ref('mart_player_scoring') }}
where fouls_drawn_per_36 is not null and season < '2005-06'

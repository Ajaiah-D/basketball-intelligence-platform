-- One row per game, oriented home versus away.
--
-- A handful of neutral-site games (NBA Cup, international) list BOTH teams
-- with '@' in the matchup string, so picking the home team by 'vs.' alone
-- drops them entirely. Rank instead: the true home side ranks first when
-- one exists. A neutral game takes the schedule's home side, the side its
-- prediction was made for, so the two can be compared; without a schedule
-- row it falls back to the lower team_id. Either way it is exactly one row,
-- flagged as neutral.
--
-- is_neutral_site is true only when the source marks both sides away -
-- it misses games that were genuinely neutral-site but got a nominal
-- home team from the feed anyway, including the entire 2020 Orlando
-- bubble (88 games) and pre-2024-25 international games. Do not treat
-- this flag as "every neutral-site game"; see fct_team_game's model
-- description in _marts_models.yml for the exact gap.

with ranked as (
    select
        g.*,
        row_number() over (
            partition by g.game_id
            order by
                (g.matchup like '%vs.%') desc,
                coalesce(g.team_id = s.home_team_id, false) desc,
                g.team_id
        ) as side,
        count(*) filter (where g.matchup like '%vs.%') over (
            partition by g.game_id
        ) = 0 as is_neutral_site
    from {{ ref('int_team_game_opponent') }} g
    left join {{ ref('stg_schedule') }} s on s.game_id = g.game_id
)

select
    season,
    game_id,
    game_date,
    is_neutral_site,
    team_id                  as home_team_id,
    team_abbreviation        as home_team_abbreviation,
    opp_team_id              as away_team_id,
    opp_team_abbreviation    as away_team_abbreviation,
    points                   as home_points,
    opp_points               as away_points,
    points - opp_points      as margin,
    points > opp_points      as home_won,
    field_goals_attempted + 0.44 * free_throws_attempted
        - offensive_rebounds + turnovers          as home_possessions
from ranked
where side = 1

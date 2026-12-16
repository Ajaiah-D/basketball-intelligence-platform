-- One row per team, season, side and skill, for the seasons with team
-- scouting pulls (2024-25 on): how often the team does it (frequency) and how
-- well (efficiency), with league percentiles. Long format, so a new skill is
-- new rows, not new columns.
--
-- side 'offense' is the team's own attack; 'defense' is what opponents did
-- against it. efficiency_pctile is always "100 = best for this team": on
-- defense, allowing fewer points per possession or a lower FG% ranks higher.
-- frequency_pctile is style, not quality: 100 = does it the most. For factor
-- rows frequency_pctile equals efficiency_pctile (the factor is its own
-- frequency, so it is ranked the way its quality is).
--
-- skill_group play_type: Synergy share of possessions and points per possession.
-- skill_group zone:      share of field goal attempts by zone and FG% there.
-- skill_group factor:    three Four Factors from mart_team_profile, where
--                        frequency is the factor itself.
--
-- volume is the season total behind the frequency (possessions for play
-- types, field goal attempts for zones, null for factors) and games is the
-- count that volume / games divides by. For play types it is the NBA's own GP
-- on that team, side and play type row (the games the team appears in for it,
-- which can be fewer than the games it played); for zones and factors it is
-- the team's games in the game logs.

with play_types as (
    select season, team_id, team_abbreviation, side,
           'play_type' as skill_group, play_type as skill,
           poss_share as frequency, ppp as efficiency,
           possessions as volume, games_played
    from {{ ref('stg_team_play_types') }}
),

zones_long as (
    select season, team_id, side, 'restricted_area' as skill,
           restricted_area_fga as fga, restricted_area_fgm as fgm
    from {{ ref('stg_team_shot_locations') }}
    union all
    select season, team_id, side, 'paint', paint_fga, paint_fgm
    from {{ ref('stg_team_shot_locations') }}
    union all
    select season, team_id, side, 'mid_range', mid_range_fga, mid_range_fgm
    from {{ ref('stg_team_shot_locations') }}
    union all
    select season, team_id, side, 'corner_three', corner_three_fga, corner_three_fgm
    from {{ ref('stg_team_shot_locations') }}
    union all
    select season, team_id, side, 'above_break_three', above_break_three_fga, above_break_three_fgm
    from {{ ref('stg_team_shot_locations') }}
),

team_names as (
    select distinct season, team_id, team_abbreviation
    from {{ ref('mart_team_profile') }}
),

zones as (
    select
        z.season, z.team_id, n.team_abbreviation, z.side,
        'zone' as skill_group, z.skill,
        100 * z.fga / nullif(sum(z.fga) over (partition by z.season, z.team_id, z.side), 0)
            as frequency,
        100 * z.fgm / nullif(z.fga, 0) as efficiency,
        z.fga as volume, cast(null as integer) as games_played
    from zones_long z
    join team_names n on n.season = z.season and n.team_id = z.team_id
),

scouting_seasons as (
    select distinct season from {{ ref('stg_team_play_types') }}
),

profile as (
    select p.*
    from {{ ref('mart_team_profile') }} p
    join scouting_seasons s on s.season = p.season
),

factors as (
    select season, team_id, team_abbreviation, 'offense' as side, 'factor' as skill_group,
           'offensive_rebounding' as skill,
           offensive_rebound_pct as frequency, offensive_rebound_pct as efficiency,
           cast(null as double) as volume, cast(null as integer) as games_played
    from profile
    union all
    -- The opponent's offensive rebound rate: 100 minus the team's defensive one.
    select season, team_id, team_abbreviation, 'defense', 'factor', 'offensive_rebounding',
           100 - defensive_rebound_pct, 100 - defensive_rebound_pct,
           cast(null as double), cast(null as integer)
    from profile
    union all
    select season, team_id, team_abbreviation, 'offense', 'factor', 'turnovers',
           turnover_pct, turnover_pct, cast(null as double), cast(null as integer)
    from profile
    union all
    select season, team_id, team_abbreviation, 'defense', 'factor', 'turnovers',
           opp_turnover_pct, opp_turnover_pct, cast(null as double), cast(null as integer)
    from profile
    union all
    select season, team_id, team_abbreviation, 'offense', 'factor', 'free_throws',
           free_throw_rate, free_throw_rate, cast(null as double), cast(null as integer)
    from profile
    union all
    select season, team_id, team_abbreviation, 'defense', 'factor', 'free_throws',
           opp_free_throw_rate, opp_free_throw_rate, cast(null as double), cast(null as integer)
    from profile
),

team_games as (
    select season, team_id, count(distinct game_id) as games
    from {{ ref('mart_player_game') }}
    group by season, team_id
),

all_skills as (
    select * from play_types
    union all select * from zones
    union all select * from factors
),

directed as (
    select
        *,
        -- The value where higher is better for this team on this side.
        case
            when side = 'offense' and skill = 'turnovers' then -efficiency
            when side = 'defense' and skill = 'turnovers' then efficiency
            when side = 'defense' then -efficiency
            else efficiency
        end as efficiency_good
    from all_skills
),

ranked as (
    select
        season, team_id, team_abbreviation, side, skill_group, skill,
        round(frequency, 2)  as frequency,
        round(efficiency, 3) as efficiency,
        volume, games_played,
        case when frequency is null then null else
            round(100 * (1 - (rank() over (partition by season, side, skill
                                           order by frequency desc nulls last) - 1)
                / nullif(count(frequency) over (partition by season, side, skill) - 1, 0)), 1)
        end as raw_frequency_pctile,
        case when efficiency_good is null then null else
            round(100 * (1 - (rank() over (partition by season, side, skill
                                           order by efficiency_good desc nulls last) - 1)
                / nullif(count(efficiency_good) over (partition by season, side, skill) - 1, 0)), 1)
        end as efficiency_pctile,
        case when efficiency_good is null then null else
            rank() over (partition by season, side, skill order by efficiency_good desc nulls last)
        end as efficiency_rank
    from directed
)

select
    r.season, r.team_id, r.team_abbreviation, r.side, r.skill_group, r.skill,
    r.frequency, r.efficiency,
    -- volume: season possessions (play types) or field goal attempts (zones);
    -- null for factors. games: the NBA's GP for the play type row, else the
    -- team's games in the game logs that season.
    r.volume, coalesce(r.games_played, g.games) as games,
    -- A factor's frequency is the factor itself, so it is ranked the way its
    -- quality is (fewer turnovers is better): the two percentiles are equal.
    case when r.skill_group = 'factor' then r.efficiency_pctile
         else r.raw_frequency_pctile end as frequency_pctile,
    r.efficiency_pctile, r.efficiency_rank
from ranked r
left join team_games g on g.season = r.season and g.team_id = r.team_id

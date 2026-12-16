-- One row per player, season, team and skill, for the seasons with team
-- scouting pulls: how much he does it and how well, against every player
-- with a real sample. The Scouting tab's personnel check reads it: is he in
-- the rotation, and is he capable at the skill that punishes a weakness?
--
-- volume and efficiency are season-wide (a traded player's teams added
-- up); volume_team is his volume for that team, for play types only.
-- efficiency_pctile is among sample_ok players, 100 = best, null otherwise.
-- Samples: play types 25+ possessions, zones 30+ attempts, factors 300+ minutes.
-- Factor skills: offensive_rebounding (OREB%), free_throws (fouls drawn
-- per 36), turnovers (steals plus deflections per 36: forcing turnovers).

with scouting_seasons as (
    select distinct season from {{ ref('stg_team_play_types') }}
),

player_teams as (
    select t.season, t.player_id, t.player_name, t.team_id, t.team_abbreviation
    from {{ ref('mart_player_team_season') }} t
    join scouting_seasons s on s.season = t.season
),

pt_team as (
    select p.season, p.player_id, p.team_id, p.play_type as skill,
           p.possessions, p.ppp
    from {{ ref('stg_player_play_types') }} p
    join scouting_seasons s on s.season = p.season
),

pt_season as (
    select season, player_id, skill,
           sum(possessions) as volume,
           sum(possessions * ppp) / nullif(sum(possessions), 0) as efficiency
    from pt_team
    group by all
),

play_types as (
    select t.season, t.player_id, t.team_id, 'play_type' as skill_group, t.skill,
           t.possessions as volume_team, s.volume, s.efficiency,
           s.volume >= 25 as sample_ok
    from pt_team t
    join pt_season s using (season, player_id, skill)
),

zones_long as (
    select season, player_id, 'restricted_area' as skill,
           restricted_area_fga as fga, restricted_area_fgm as fgm
    from {{ ref('stg_player_shot_locations') }}
    union all
    select season, player_id, 'paint', paint_fga, paint_fgm
    from {{ ref('stg_player_shot_locations') }}
    union all
    select season, player_id, 'mid_range', mid_range_fga, mid_range_fgm
    from {{ ref('stg_player_shot_locations') }}
    union all
    select season, player_id, 'corner_three', corner_three_fga, corner_three_fgm
    from {{ ref('stg_player_shot_locations') }}
    union all
    select season, player_id, 'above_break_three', above_break_three_fga, above_break_three_fgm
    from {{ ref('stg_player_shot_locations') }}
),

zones as (
    select pt.season, pt.player_id, pt.team_id, 'zone' as skill_group, z.skill,
           null::double as volume_team, z.fga as volume,
           100 * z.fgm / nullif(z.fga, 0) as efficiency,
           z.fga >= 30 as sample_ok
    from zones_long z
    join player_teams pt on pt.season = z.season and pt.player_id = z.player_id
),

factor_values as (
    select s.season, s.player_id, 'offensive_rebounding' as skill,
           s.minutes, s.offensive_rebound_pct as value
    from {{ ref('mart_player_season') }} s
    union all
    select s.season, s.player_id, 'free_throws', s.minutes, c.fouls_drawn_per_36
    from {{ ref('mart_player_season') }} s
    join {{ ref('mart_player_scoring') }} c using (season, player_id)
    union all
    select d.season, d.player_id, 'turnovers', d.minutes,
           coalesce(d.steals_per_36, 0) + coalesce(d.deflections_per_36, 0)
    from {{ ref('mart_player_defense') }} d
),

factors as (
    select pt.season, pt.player_id, pt.team_id, 'factor' as skill_group, f.skill,
           null::double as volume_team, f.minutes as volume, f.value as efficiency,
           coalesce(f.minutes >= 300 and f.value is not null, false) as sample_ok
    from factor_values f
    join player_teams pt on pt.season = f.season and pt.player_id = f.player_id
),

all_skills as (
    select * from play_types
    union all select * from zones
    union all select * from factors
),

ranked as (
    -- One value per player-season-skill (the team rows repeat it).
    select season, player_id, skill,
           round(100 * percent_rank() over (partition by season, skill order by efficiency), 1)
               as efficiency_pctile
    from (
        select distinct season, player_id, skill, efficiency
        from all_skills
        where sample_ok
    )
)

select
    a.season, a.player_id, pt.player_name, a.team_id, pt.team_abbreviation,
    a.skill_group, a.skill,
    a.volume_team, a.volume,
    round(a.efficiency, 3) as efficiency,
    r.efficiency_pctile,
    a.sample_ok
from all_skills a
join player_teams pt
  on pt.season = a.season and pt.player_id = a.player_id and pt.team_id = a.team_id
left join ranked r
  on r.season = a.season and r.player_id = a.player_id and r.skill = a.skill and a.sample_ok

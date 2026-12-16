-- One row per team, season and side, 2024-25 on: field goals by zone as
-- season totals (LeagueDashTeamShotLocations, "By Zone"). side 'offense' is
-- the team's own shots, 'defense' its opponents' shots against it. A zone
-- with no attempts comes back null, so it is 0 here.

select
    cast(season as varchar)                                     as season,
    cast("TEAM_ID" as bigint)                                   as team_id,
    cast("SIDE" as varchar)                                     as side,
    coalesce(cast("RESTRICTED_AREA_FGA" as double), 0)          as restricted_area_fga,
    coalesce(cast("RESTRICTED_AREA_FGM" as double), 0)          as restricted_area_fgm,
    coalesce(cast("IN_THE_PAINT_NON_RA_FGA" as double), 0)      as paint_fga,
    coalesce(cast("IN_THE_PAINT_NON_RA_FGM" as double), 0)      as paint_fgm,
    coalesce(cast("MID_RANGE_FGA" as double), 0)                as mid_range_fga,
    coalesce(cast("MID_RANGE_FGM" as double), 0)                as mid_range_fgm,
    coalesce(cast("CORNER_3_FGA" as double), 0)                 as corner_three_fga,
    coalesce(cast("CORNER_3_FGM" as double), 0)                 as corner_three_fgm,
    coalesce(cast("ABOVE_THE_BREAK_3_FGA" as double), 0)        as above_break_three_fga,
    coalesce(cast("ABOVE_THE_BREAK_3_FGM" as double), 0)        as above_break_three_fgm
from {{ source('raw', 'team_shot_locations') }}
qualify row_number() over (partition by season, "TEAM_ID", "SIDE" order by "TEAM_ID") = 1

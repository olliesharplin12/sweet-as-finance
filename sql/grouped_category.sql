WITH per_category AS (
    SELECT category,
           CASE WHEN category IN ('Wants', 'Activity', 'Party', 'Eat Out')
                THEN 'Wants, Activity, Party & Eat Out'
                ELSE category END AS category_group,
           SUM(amount_nzd) AS total,
           GROUP_CONCAT(NULLIF(note, '') || ' ($' || printf('%.2f', ABS(amount_nzd)) || ')', ', ') AS items
    FROM v_spend
    WHERE effective_date BETWEEN '2027-XX-01' AND '2027-XX-XX'
      AND category NOT IN ('Income', 'Investing', 'Transfer', 'Other')
    GROUP BY category
)
SELECT category_group,
       ROUND(SUM(total), 2) AS total_nzd,
       CASE WHEN category_group = 'Wants, Activity, Party & Eat Out'
            THEN GROUP_CONCAT(category || ' ($' || printf('%.2f', ABS(total)) || ')', ', ')
            ELSE GROUP_CONCAT(items, ', ')
       END AS items
FROM per_category
GROUP BY category_group
ORDER BY total_nzd;
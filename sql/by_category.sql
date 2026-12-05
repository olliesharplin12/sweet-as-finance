SELECT category,
       ROUND(SUM(amount_nzd), 2) AS total_nzd,
       GROUP_CONCAT(label, ', ') AS items
FROM (
    SELECT category, amount_nzd,
           NULLIF(note, '') || ' ($' || printf('%.2f', ABS(amount_nzd)) || ')' AS label
    FROM v_spend
    WHERE effective_date BETWEEN '2027-XX-01' AND '2027-XX-XX'
      AND category NOT IN ('Transfer', 'Other')
    ORDER BY amount_nzd
)
GROUP BY category
ORDER BY total_nzd;
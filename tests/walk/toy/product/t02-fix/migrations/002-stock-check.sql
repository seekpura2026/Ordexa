alter table item add constraint stock_never_negative check (stock >= 0);

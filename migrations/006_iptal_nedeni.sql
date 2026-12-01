alter table appointments add column cancel_reason text
    check (cancel_reason in ('student', 'out_of_order'));
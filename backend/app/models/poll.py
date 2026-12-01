from datetime import datetime

from app.extensions import db


class Poll(db.Model):
    __tablename__ = "polls"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    start_at = db.Column(db.DateTime, nullable=True)
    end_at = db.Column(db.DateTime, nullable=True)
    scheduled_publish_at = db.Column(db.DateTime, nullable=True, index=True)
    current_round = db.Column(db.Integer, nullable=False, default=1)
    is_published = db.Column(db.Boolean, nullable=False, default=False)
    published_at = db.Column(db.DateTime, nullable=True)
    manually_closed = db.Column(db.Boolean, nullable=False, default=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator = db.relationship("User", foreign_keys=[created_by])
    options = db.relationship(
        "PollOption",
        back_populates="poll",
        cascade="all, delete-orphan",
        order_by="PollOption.position",
    )


class PollOption(db.Model):
    __tablename__ = "poll_options"
    __table_args__ = (
        db.UniqueConstraint("id", "poll_id", name="uq_poll_options_id_poll"),
    )

    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("polls.id", ondelete="CASCADE"), nullable=False)
    label = db.Column(db.String(300), nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)

    poll = db.relationship("Poll", back_populates="options")


class PollVote(db.Model):
    __tablename__ = "poll_votes"
    __table_args__ = (
        db.UniqueConstraint("poll_id", "round_number", "user_id", name="uq_poll_vote_round_user"),
        db.ForeignKeyConstraint(
            ["option_id", "poll_id"],
            ["poll_options.id", "poll_options.poll_id"],
            name="fk_poll_votes_option_poll",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("polls.id", ondelete="CASCADE"), nullable=False)
    round_number = db.Column(db.Integer, nullable=False, default=1)
    option_id = db.Column(db.Integer, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    comment = db.Column(db.String(1000), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    poll = db.relationship("Poll", backref="votes", foreign_keys=[poll_id])
    option = db.relationship("PollOption", foreign_keys=[option_id, poll_id], viewonly=True)
    user = db.relationship("User")


class PollRound(db.Model):
    __tablename__ = "poll_rounds"
    __table_args__ = (
        db.UniqueConstraint("poll_id", "round_number", name="uq_poll_round_number"),
    )

    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("polls.id", ondelete="CASCADE"), nullable=False)
    round_number = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    start_at = db.Column(db.DateTime, nullable=True)
    end_at = db.Column(db.DateTime, nullable=True)
    published_at = db.Column(db.DateTime, nullable=True)
    closed_at = db.Column(db.DateTime, nullable=False)
    eligible_employees = db.Column(db.Integer, nullable=False)
    options_snapshot = db.Column(db.JSON, nullable=False)

from sqlalchemy.dialects.postgresql import UUID as PGUUID
from uuid import UUID, uuid4

from datetime import datetime, timezone

from app.extensions import db


class CommonModel(db.Model):
    """
    CommonModel is an abstract class that contains the common fields
    """
    __abstract__ = True
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def save(self):
        db.session.add(self)
        db.session.commit()

    def update(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)
        db.session.commit()

    def delete(self):
        db.session.delete(self)
        db.session.commit()

    def __repr__(self):
        return "<{}>".format(self.__class__.__name__)
    
 
        
    def as_dict(self):
        """Converts model instance to a dictionary."""
        return {column.name: getattr(self, column.name) for column in self.__table__.columns}
 

class SurrogatePK(object):
    """
    A mixin that adds a surrogate integer 'primary key' column named ``id`` to any declarative-mapped class.
    """
    __table_args__ = {"extend_existing": True}
    id = db.Column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)

    @classmethod
    def get_by_id(cls, record_id):
        """Look up a row by its UUID primary key."""
        try:
            pk = UUID(record_id) if isinstance(record_id, str) else record_id
            return db.session.get(cls, pk)
        except (ValueError, AttributeError):
            return None
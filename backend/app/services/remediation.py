"""Declarative remediation proposals and approval workflow. No production actions."""
from pydantic import BaseModel, Field
from .simulation import TwinConfig,replay
from ..domain import now,uid


class Proposal(BaseModel):
    title:str=Field(min_length=1,max_length=200)
    rationale:str=Field(min_length=1,max_length=4000)
    config:TwinConfig=Field(default_factory=TwinConfig)


def make_proposal(record, body, actor):
    trial=replay(record['trace'],body.config)
    return {'id':uid(),'created':now(),'trace_id':record['trace']['trace_id'],'title':body.title,
            'rationale':body.rationale,'config':body.config.model_dump(),'proposed_by':actor,'status':'pending',
            'simulation':{'original_findings':trial['original_findings'],'remaining_findings':trial['remaining_findings'],
                          'original_metrics':trial['original_metrics'],'simulated_metrics':trial['simulated_metrics']},
            'limitation':'Approval is a recorded human decision. This application cannot execute the production remediation.'}

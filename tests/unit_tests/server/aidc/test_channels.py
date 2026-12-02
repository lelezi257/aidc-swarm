from jiuwenswarm.server.aidc.cases import CaseLedger
from jiuwenswarm.server.aidc.channels import ChannelBindings
import pytest


def test_channel_binding_rechecks_case_and_member_on_redelivery(tmp_path):
    ledger=CaseLedger(tmp_path/'db')
    case=ledger.open('west','web','a','goal','chief',{},'eve')
    channels=ChannelBindings(ledger)
    users=[{'role':'edit','tenant':'west','id':'eve'}]
    channels.bind('west','wechat','external','eve')
    args=('west','wechat','external','m1',case,'where are we?',users)
    receipt=channels.deliver(*args)
    assert receipt==channels.deliver(*args)
    assert len(ledger.outstanding())==2
    with pytest.raises(PermissionError):
        channels.deliver(*args[:-1],[{'role':'view','tenant':'west','id':'eve'}])
    channels.bind('west','wechat','external',None)
    with pytest.raises(PermissionError):
        channels.deliver(*args)


def test_delivery_retries_never_start_a_second_agent_turn(tmp_path):
    ledger=CaseLedger(tmp_path/'db')
    case=ledger.open('west','web','a','goal','chief',{},'eve')
    channels=ChannelBindings(ledger)
    members=[{'role':'edit','tenant':'west','id':'eve'}]
    channels.bind('west','wecom','bot-user','eve')
    args=('west','wecom','bot-user','m2')
    delivery=channels.deliver(*args,case,'status',members)
    assert channels.outbound(*args,members,'claim')['status']=='waiting'
    ledger.accepted(delivery,'r1')
    ledger.ended(delivery,'completed',['answer'])
    assert channels.outbound(*args,members,'claim')['submit']
    assert not channels.outbound(*args,members,'claim')['submit']
    assert channels.outbound(*args,members,'submitted')['status']=='submitted_unverified'
    channels.bind('west','wecom','bot-user',None)
    with pytest.raises(PermissionError):
        channels.outbound(*args,members,'claim')

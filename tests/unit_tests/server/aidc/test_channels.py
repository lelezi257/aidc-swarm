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


def test_revoked_failed_and_uncertain_channel_deliveries(tmp_path):
    from cryptography.fernet import Fernet

    ledger = CaseLedger(tmp_path/"db")
    case = ledger.open("west","web","a","goal","chief",{},"lead")
    ledger.share("west",case,"lead","operator","edit")
    ch = ChannelBindings(ledger,Fernet(Fernet.generate_key()))
    ch.bind("west","wechat","mobile","operator")
    actors = [{"role":"edit","tenant":"west","id":"operator"}]
    base = ("west","wechat","mobile")
    def enqueue(key, outcome):
        delivery = ch.deliver(*base,key,case,"check",actors,{"session":"original"},"gw")
        ledger.accepted(delivery,key)
        ledger.ended(delivery,outcome,["do not send the contents by default"])
        return delivery

    enqueue("failed","failed")
    assert not ch.poll("west","wechat",True,actors,"gw")["submit"]
    assert ledger.history("west",case)[-1]["kind"]=="channel.agent_failed"
    enqueue("revoked","completed")
    ledger.share("west",case,"lead","operator","none")
    assert not ch.poll("west","wechat",True,actors,"gw")["submit"]
    assert ledger.history("west",case)[-1]["kind"]=="channel.cancelled"

    ledger.share("west",case,"lead","operator","edit")
    uncertain = enqueue("uncertain","completed")
    assert not ch.poll("west","wechat",False,actors,"gw")["submit"]
    assert ch.poll("west","wechat",True,actors,"gw")["text"]==""
    # Crash after claiming or a transport failure leaves the receipt checkable, without replay.
    assert not ch.poll("west","wechat",True,actors,"gw")["submit"]
    assert ch.outbound(*base,"uncertain",actors,"unknown","gw")["status"]=="unknown"
    with pytest.raises(PermissionError):
        ch.confirm(*base,case,uncertain,actors,"other")
    assert ch.confirm(*base,case,uncertain,actors,"gw")["status"]=="confirmed"
    enqueue("unbind","completed")
    ch.bind("west","wechat","mobile",None)
    ch.bind("west","wechat","mobile","operator")
    assert not ch.poll("west","wechat",True,actors,"gw")["submit"]
